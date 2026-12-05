"""驗證名稱搜尋、上限、取消、設定與檔案系統例外。"""

import json
import os
from pathlib import Path
import stat
import subprocess
from threading import Event
from types import SimpleNamespace

import pytest

import finder
import main
import finder.scanner
from finder import Config, Favorites, Item, Root, load_config, match_rank, scan_names, search_favorites
from finder.browse import dir_entry_item
from finder.paths import REPARSE_POINT
from main import RequestGate


@pytest.mark.parametrize("query,name,expected", [
    ("rpt", "report.xlsx", None), ("REPORT", "report.xlsx", 0),
    ("報告", "月度報告.xlsx", 0), ("rpt", "rpt.xlsx", 0),
    ("rpt", "part.txt", None), ("aaa", "abca", None),
    ("aaa", "aabca", None), ("ss", "straße.txt", 0),
    ("契變 2026", "2026_契變報告.xlsx", 1),
    ("契變 2026", "契變報告.xlsx", None),
    ("REPORT\t2026", "2026_report.xlsx", 1),
    ("  ", "report.xlsx", None),
    ("報告", "報表_公告.xlsx", None),
    # 全形英數與 NFD 組合字元（常見於 macOS 壓縮檔）視同一般輸入。
    ("ＡＢＣ", "abc.txt", 0), ("abc", "ＡＢＣ.txt", 0),
    ("café", "café.txt", 0), ("café", "CAFÉ.txt", 0),
    ("２０２６ 契變", "2026_契變.xlsx", 1), ("ＡＢＣ", "ab.txt", None),
])
def test_all_keywords_must_match_complete_substrings(query, name, expected):
    assert match_rank(query, name) == expected


def test_full_width_and_decomposed_names_match_in_scans_filters_and_favorites(project, tmp_path):
    config, _ = project
    root = config.roots[0].path
    decomposed = root / "café_報告.txt"
    wide = root / "ＡＢＣ２０２６.sql"
    decomposed.touch()
    wide.touch()
    assert [item.path for item in scan_names(config, "café 報告").items] == [decomposed]
    report = scan_names(config, "abc 2026 ext:sql")
    assert [item.path for item in report.items] == [wide]
    report = scan_names(config, "CAFÉ", directory=root, recursive=False)
    assert [item.path for item in report.items] == [decomposed]
    favorites = Favorites(tmp_path / "favorites.json")
    favorites.toggle(wide)
    assert [item.path for item in search_favorites(favorites, "ａｂｃ", Event()).items] == [wide]
    # 名稱排序也使用相同正規化，全形字母排在對應的半形字母位置。
    items = [Item(root / name, False) for name in ("c.txt", "Ｂ.txt", "a.txt")]
    assert [item.name for item in sorted(items, key=lambda item: finder.search_key("", item, "name"))] == ["a.txt", "Ｂ.txt", "c.txt"]


def test_recursive_same_names_and_no_content_reads(project, monkeypatch):
    config, _ = project
    expected = set()
    for root in config.roots:
        deep = root.path / "第一層" / "第二層"
        deep.mkdir(parents=True)
        file = deep / "REPORT.xlsx"
        file.write_text("檔案內容不得被搜尋讀取", encoding="utf-8")
        expected.add(file)
    monkeypatch.setattr(Path, "read_text", lambda *args, **kwargs: pytest.fail("名稱搜尋不得讀取內容"))
    report = scan_names(config, "report")
    assert report.complete
    assert report.total == 3
    assert {item.path for item in report.items} == expected
    assert len({item.path.parent for item in report.items}) == 3


def test_sort_priority(project):
    config, _ = project
    root = config.roots[0].path
    for name in ("rpt", "rptLong", "rapt"):
        (root / name).mkdir()
    for name in ("rpt.b", "rpt.a", "xrpt.txt", "report.xlsx"):
        (root / name).touch()
    report = scan_names(config, "rpt")
    assert [item.name for item in report.items] == ["rpt", "rptLong", "rpt.a", "rpt.b", "xrpt.txt"]


def test_folders_precede_files_with_better_text_rank(project):
    config, _ = project
    root = config.roots[0].path
    folder = root / "2026_契變報告"
    folder.mkdir()
    (root / "契變 2026.xlsx").touch()
    (root / "契變.xlsx").touch()
    report = scan_names(config, "契變 2026")
    assert report.total == 2
    assert report.items[0].path == folder
    assert report.items[1].name == "契變 2026.xlsx"


def test_search_and_browse_capture_filesystem_modified_time(project):
    config, _ = project
    folder = config.roots[0].path / "report"
    folder.mkdir()
    file = folder / "report.xlsx"
    file.touch()
    os.utime(file, (1_700_000_000, 1_700_000_000))
    os.utime(folder, (1_600_000_000, 1_600_000_000))
    report = scan_names(config, "report")
    by_path = {item.path: item for item in report.items}
    assert by_path[file].modified_at == file.stat().st_mtime
    assert by_path[folder].modified_at == folder.stat().st_mtime
    assert finder.browse_folder(folder).items[0].modified_at == file.stat().st_mtime
    assert Item(file, False).modified_text == "無法取得"


def test_all_matches_are_returned_without_200_limit(project):
    """平面索引沒有 200 筆結果上限；清單只繪製可見列。"""
    config, _ = project
    root = config.roots[0].path
    for number in reversed(range(230)):
        (root / f"item{number:03}.txt").touch()
    (config.roots[2].path / "item").mkdir()
    report = scan_names(config, "item")
    assert report.total == len(report.items) == 231
    assert report.items[0].is_dir
    assert report.items[-1].name == "item229.txt"
    assert "命中總數 231" in report.status()


def test_cancelled_search_is_explicitly_incomplete(project, monkeypatch):
    config, _ = project
    for number in range(10):
        (config.roots[0].path / f"item{number}").touch()
    index = finder.build_index(config)
    cancel = Event()
    monkeypatch.setattr(finder.search, "CANCEL_CHECK_EVERY", 2)
    original = finder.search.compile_query

    def cancelling(text):
        compiled = original(text)
        cancel.set()
        return compiled

    monkeypatch.setattr(finder.search, "compile_query", cancelling)
    report = scan_names(config, "item", cancel, index)
    assert report.cancelled and not report.complete
    assert "已取消" in report.status()


def test_pre_cancelled_scan_and_empty_query(project):
    config, _ = project
    cancel = Event()
    cancel.set()
    index = finder.build_index(config)
    assert scan_names(config, "x", cancel, index).cancelled
    assert scan_names(config, "").total == 0


def test_partial_index_is_marked_incomplete(project, monkeypatch):
    """第一次建立索引時邊掃邊搜尋；結果標示「索引建立中」。"""
    config, _ = project
    (config.roots[0].path / "report.txt").touch()
    index = finder.build_index(config)
    monkeypatch.setattr(index, "state", lambda: finder.IndexState(1, building=True, ready=False))
    report = scan_names(config, "report", index=index)
    assert report.indexing and not report.complete
    assert "索引建立中" in report.status()


def test_generation_protects_against_old_results():
    gate = RequestGate()
    old_generation, old_cancel = gate.invalidate()
    new_generation, _ = gate.invalidate()
    assert old_cancel.is_set()
    assert not gate.accepts(old_generation)
    assert gate.accepts(new_generation)


def test_overlap_roots_do_not_duplicate(project):
    config, _ = project
    nested = config.roots[0].path / "report"
    nested.mkdir()
    (nested / "report.xlsx").touch()
    overlap = Config((config.roots[0], Root("重疊", nested), config.roots[2]))
    for roots in (overlap.roots, tuple(reversed(overlap.roots))):
        report = scan_names(Config(roots), "report")
        assert report.total == 2
        assert len({item.path for item in report.items}) == 2


@pytest.mark.parametrize("error", [PermissionError("拒絕讀取"), FileNotFoundError("磁碟斷線"), OSError(53, "網路錯誤")])
def test_unreadable_directory_keeps_other_results(project, monkeypatch, error):
    config, _ = project
    blocked = config.roots[0].path / "blocked"
    blocked.mkdir()
    (config.roots[1].path / "report.txt").touch()
    original = os.scandir

    def denied(path):
        if Path(path) == blocked:
            raise error
        return original(path)

    monkeypatch.setattr(finder.scanner.os, "scandir", denied)
    report = scan_names(config, "report")
    assert report.total == 1
    # 建立索引時讀不到的資料夾另外列出，不讓 C:\ 上常見的權限錯誤把每次搜尋都標成不完整。
    assert report.complete and len(report.index_errors) == 1
    assert str(blocked) in report.index_errors[0]
    assert "無法讀取" in report.status()


def test_missing_root_does_not_abort_scan(project):
    config, _ = project
    config.roots[0].path.rmdir()
    (config.roots[1].path / "report.txt").touch()
    report = scan_names(config, "report")
    assert report.total == 1 and report.index_errors


def test_reparse_point_is_excluded():
    class FakeEntry:
        path = "C:\\假測試\\loop"

        def stat(self, follow_symlinks):
            assert not follow_symlinks
            return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=REPARSE_POINT)

        def is_symlink(self):
            return False

    assert dir_entry_item(FakeEntry()) is None


@pytest.mark.skipif(os.name != "nt", reason="此案例驗證 Windows junction")
def test_real_windows_junction_does_not_recurse(project):
    config, _ = project
    root = config.roots[0].path
    (root / "report.txt").touch()
    link = root / "loop"
    result = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(root)], capture_output=True)
    assert result.returncode == 0, "測試用 junction 建立失敗"
    report = scan_names(config, "report")
    assert report.total == 1
    assert report.skipped_links == 1


@pytest.mark.parametrize("roots", [[], [{"path": "relative"}] * 3, [{"path": ""}] * 3, [None] * 3])
def test_invalid_config_shape(tmp_path, roots):
    file = tmp_path / "config.json"
    file.write_text(json.dumps({"roots": roots}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_config(file)


@pytest.mark.parametrize("field,value", [("refresh_minutes", -1), ("refresh_minutes", True), ("refresh_minutes", "10"),
                                         ("refresh_minutes", 99999), ("extensions", "sql"), ("excludes", [1])])
def test_invalid_index_settings(project, field, value):
    _, file = project
    data = json.loads(file.read_text(encoding="utf-8"))
    data[field] = value
    file.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=field):
        load_config(file)


def test_old_scan_limit_setting_is_ignored(project):
    _, file = project
    data = json.loads(file.read_text(encoding="utf-8"))
    data["max_scan_entries"] = 3
    file.write_text(json.dumps(data), encoding="utf-8")
    assert load_config(file).refresh_minutes == 10


def test_config_valid_missing_and_malformed(project, tmp_path):
    config, file = project
    assert load_config(file).roots == config.roots
    with pytest.raises(ValueError, match="無法讀取"):
        load_config(tmp_path / "missing.json")
    file.write_text("{", encoding="utf-8")
    with pytest.raises(ValueError, match="JSON"):
        load_config(file)


def test_check_cli_does_not_scan_recursively(project, monkeypatch, capsys):
    config, file = project
    monkeypatch.setattr(finder.scanner, "scan", lambda *args: pytest.fail("設定驗證不得遞迴掃描"))
    monkeypatch.setattr(main.sys, "argv", ["main.py", "--config", str(file), "--check"])
    assert main.main() == 0
    assert "可讀取" in capsys.readouterr().out
    config.roots[0].path.rmdir()
    assert main.main() == 1


def test_favorites_do_not_expand_search_scope(project, tmp_path):
    config, _ = project
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret_report.txt").touch()
    store = finder.Favorites(tmp_path / "favorites.json")
    store.toggle(outside)
    assert scan_names(config, "report").total == 0


def test_backend_loads_without_third_party_packages():
    """停用 site-packages 後仍能載入後端，確保後端沒有依賴 Textual。"""
    result = subprocess.run(
        [main.sys.executable, "-S", "-c", "import finder; assert finder.match_rank('契變 2026', '2026_契變.xlsx') is not None"],
        cwd=Path(finder.__file__).parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
