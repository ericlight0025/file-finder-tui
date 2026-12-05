"""掃描器與記憶體平面索引：類型、排除、進度、取消與換新；只使用暫存資料。"""

from threading import Event

import pytest

import finder
import finder.scanner
from finder import FlatIndex, scan_names
from finder.scanner import Excluder, scan


def roots_of(config):
    return tuple(root.path for root in config.roots)


def test_extensions_are_case_insensitive_and_folders_always_indexed(project):
    config, _ = project
    root = config.roots[0].path
    (root / "Folder").mkdir()
    for name in ("A.JAVA", "b.Sql", "c.txt", "d.md", "e.docx", "f.java.bak"):
        (root / "Folder" / name).touch()
    out = []
    assert scan(roots_of(config), ("java", "sql", "txt", "md"), (), out, Event()).complete
    names = {entry[1] for entry in out}
    assert names == {"root0", "root1", "root2", "Folder", "A.JAVA", "b.Sql", "c.txt", "d.md"}


@pytest.mark.parametrize("pattern,hidden", [
    ("node_modules", {"node_modules", "lib.js"}),
    ("*.tmp", {"cache.tmp"}),
    ("{root}/build", {"build", "out.js"}),
    ("{root}\\build", {"build", "out.js"}),
])
def test_excludes_by_name_glob_or_full_path(project, pattern, hidden):
    config, _ = project
    root = config.roots[0].path
    (root / "node_modules").mkdir()
    (root / "node_modules" / "lib.js").touch()
    (root / "build").mkdir()
    (root / "build" / "out.js").touch()
    (root / "cache.tmp").touch()
    (root / "keep.js").touch()
    out = []
    scan((root,), (), (pattern.replace("{root}", str(root)),), out, Event())
    names = {entry[1] for entry in out}
    assert "keep.js" in names
    assert not names & hidden


def test_excluder_matches_full_paths_case_insensitively(tmp_path):
    excluder = Excluder((str(tmp_path / "Build"),))
    assert excluder.skip("x", finder.path_key(tmp_path / "build" / "x"))
    assert not excluder.skip("x", finder.path_key(tmp_path / "builder"))


def test_progress_is_throttled_and_final_report_is_complete(project, monkeypatch):
    config, _ = project
    for number in range(30):
        (config.roots[0].path / f"d{number}").mkdir()
    monkeypatch.setattr(finder.scanner, "monotonic", lambda: 10.0)
    snapshots = []
    out = []
    scan(roots_of(config), (), (), out, Event(), snapshots.append)
    assert len(snapshots) == 2
    assert snapshots[-1].entries == len(out) and snapshots[-1].directories == 33
    assert snapshots[-1].directory is None


def test_unreadable_folder_and_missing_root_are_errors_not_aborts(project, monkeypatch):
    config, _ = project
    config.roots[2].path.rmdir()
    blocked = config.roots[0].path / "blocked"
    blocked.mkdir()
    (config.roots[1].path / "report.txt").touch()
    original = finder.scanner.os.scandir

    def denied(path):
        if str(path) == str(blocked):
            raise PermissionError("拒絕讀取")
        return original(path)

    monkeypatch.setattr(finder.scanner.os, "scandir", denied)
    out = []
    result = scan(roots_of(config), (), (), out, Event())
    assert result.complete and len(result.errors) == 2
    assert any("沒有讀取權限" in error for error in result.errors)
    assert any("不存在" in error for error in result.errors)
    assert any(entry[1] == "report.txt" for entry in out)


def test_first_build_is_searchable_while_scanning(project):
    """第一次建立時邊掃邊可搜尋，結果標示「索引建立中」。"""
    config, _ = project
    for root in config.roots:
        (root.path / "report.txt").touch()
    index = FlatIndex()
    index.configure(roots_of(config), (), ())
    seen = []

    def progress(snapshot):
        if snapshot.directory is not None:
            report = scan_names(config, "report", index=index)
            seen.append((report.total, report.indexing))

    index.rebuild(Event(), progress)
    assert seen and all(indexing for _, indexing in seen)
    assert scan_names(config, "report", index=index).complete


def test_rescan_swaps_only_when_complete(project):
    config, _ = project
    (config.roots[0].path / "old.txt").touch()
    index = FlatIndex()
    index.configure(roots_of(config), (), ())
    index.rebuild(Event())
    (config.roots[0].path / "new.txt").touch()
    cancel = Event()

    def stop(snapshot):
        if snapshot.directory is not None:
            cancel.set()
            # 重掃期間仍用舊的完整索引。
            assert scan_names(config, "old", index=index).complete

    result = index.rebuild(cancel, stop)
    assert result is not None and not result.complete
    assert scan_names(config, "new", index=index).total == 0
    index.rebuild(Event())
    assert scan_names(config, "new", index=index).total == 1


def test_settings_change_during_rescan_discards_result(project):
    config, _ = project
    (config.roots[0].path / "report.docx").touch()
    index = FlatIndex()
    index.configure(roots_of(config), (), ())

    def change(snapshot):
        if snapshot.directory is not None:
            index.configure(roots_of(config), ("sql",), ())

    assert index.rebuild(Event(), change) is None
    assert not index.state().ready
    index.rebuild(Event())
    assert scan_names(config, "report", index=index).total == 0


def test_configure_returns_whether_settings_changed(project):
    config, _ = project
    index = FlatIndex()
    assert index.configure(roots_of(config), ("sql",), ())
    assert not index.configure(roots_of(config), ("sql",), ())
    assert index.configure(roots_of(config), ("sql", "md"), ())


def test_config_file_defaults(project):
    _, file = project
    file.write_text(file.read_text(encoding="utf-8").replace(', "extensions": []', ""), encoding="utf-8")
    loaded = finder.load_config(file)
    assert loaded.extensions == ("java", "sql", "txt", "md")
    assert "node_modules" in loaded.excludes and loaded.refresh_minutes == 10


@pytest.mark.parametrize("text,expected", [
    ("java sql txt md", ("java", "sql", "txt", "md")),
    ("*.Java, .SQL;md  md", ("java", "sql", "md")),
    ("", ()),
    ("a/b c:d ok", ("ok",)),
])
def test_normalize_extensions(text, expected):
    assert finder.normalize_extensions(text) == expected


def test_preferences_round_trip_and_corrupt_file_falls_back(tmp_path):
    store = finder.Preferences(tmp_path / "preferences.json")
    assert store.extensions is None and not store.error
    store.save_extensions(("sql", "md"))
    assert finder.Preferences(tmp_path / "preferences.json").extensions == ("sql", "md")
    (tmp_path / "preferences.json").write_text("{", encoding="utf-8")
    broken = finder.Preferences(tmp_path / "preferences.json")
    assert broken.extensions is None and broken.error
