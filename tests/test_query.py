"""搜尋語法：關鍵字、片語、排除、萬用字元、ext:、regex:、路徑關鍵字。"""

import pytest

from finder import QueryError, compile_query
from finder.query import entry_of
from finder.models import Item
from pathlib import Path


def matches(query, path, is_dir=False):
    compiled = compile_query(query)
    return not compiled.empty and compiled.rank(entry_of(Item(Path(path), is_dir))) is not None


@pytest.mark.parametrize("query,path,expected", [
    ("契變 2026", "C:/a/2026_契變.sql", True),
    ('"契變 報告"', "C:/a/契變 報告.md", True),
    ('"契變 報告"', "C:/a/契變報告.md", False),
    ("報告 !備份", "C:/a/報告_備份.md", False),
    ("報告 !備份", "C:/a/報告.md", True),
    ("*.sql", "C:/a/x.SQL", True),
    ("*.sql", "C:/a/x.sql.bak", False),
    ("a?c.txt", "C:/a/abc.txt", True),
    ("ext:sql;md", "C:/a/x.md", True),
    ("ext:sql;md", "C:/a/x.java", False),
    ("ext:sql", "C:/a/folder.sql", False),
    ("regex:^IMG_\\d+", "C:/a/IMG_001.jpg", True),
    ("regex:^IMG_\\d+", "C:/a/xIMG_001.jpg", False),
    ("src\\main", "C:/proj/src/main/App.java", True),
    ("src/main app", "C:/proj/src/main/App.java", True),
    ("src/main", "C:/proj/test/App.java", False),
    ("ＡＢＣ", "C:/a/abc.txt", True),
])
def test_syntax(query, path, expected):
    assert matches(query, path, is_dir=path.endswith(".sql") and "folder" in path) is expected


def test_invalid_regex_is_a_clear_error():
    with pytest.raises(QueryError, match="正規表示式"):
        compile_query("regex:(")


@pytest.mark.parametrize("pattern", [
    r"^(a+)+$", r"^(?:a+)+$", r"((a+))+$", r"^(a*)*$", r"^(a{1,})+$", r"^((a+)b?)+$", r"(a+){20}$",
    r"(a|a)*$", r"(a|aa)+$", r"(ab|ab)+$", r"(\w+\s?)+$", r"(.*,)*x", r"^([^.]+)+$", r"(_\w+)*$",
])
def test_regex_that_would_never_finish_is_refused(pattern):
    """正在比對的那一筆無法取消，所以寫法本身會爆量的要在搜尋前就擋下。"""
    with pytest.raises(QueryError, match="停不下來"):
        compile_query("regex:" + pattern)


@pytest.mark.parametrize("pattern,name", [
    (r"(ERROR|WARN)\s+\w+", "error 42.log"),
    (r"^IMG_\d+", "IMG_001.jpg"),
    (r"(\d{4})-(\d{2})", "report 2026-12.xlsx"),
    (r"(ab)+", "ababab.txt"),
    (r"^v\d+(\.\d+)*\.zip$", "v1.20.3.zip"),
    (r"(-\d+)+$", "a-1-22-333"),
    (r"(\d+[_-])+\d+", "2026-12_23"),
    (r"(\([^)]*\))+", "a(1)(2).txt"),
    (r"^(IMG|DSC)_\d{4,}(\.jpg)?$", "DSC_00012.jpg"),
    (r"(foo|bar)+\.py$", "foobar.py"),
    (r"^(\d\d){3}_", "261223_a.txt"),
])
def test_everyday_regex_with_groups_still_works(pattern, name):
    assert matches("regex:" + pattern, "C:/a/" + name)


def test_plain_queries_keep_old_relevance_rule():
    compiled = compile_query("契變 2026")
    assert compiled.rank(entry_of(Item(Path("C:/契變 2026.xlsx"), False))) == 0
    assert compiled.rank(entry_of(Item(Path("C:/2026_契變.xlsx"), False))) == 1


def test_invalid_regex_report_explains_syntax(project):
    from finder import scan_names
    config, _ = project
    report = scan_names(config, "regex:(")
    assert report.status().startswith("搜尋語法錯誤") and not report.items


def test_never_ending_regex_is_reported_in_search_and_favorites(project):
    from threading import Event
    from finder import scan_names
    from finder.favorites import Favorites, search_favorites
    config, config_path = project
    target = config.roots[0].path / ("a" * 40 + "!")
    target.write_text("")
    favorites = Favorites(config_path.parent / "favorites.json")
    favorites.toggle(target)
    for report in (scan_names(config, "regex:^(a+)+$"), search_favorites(favorites, "regex:^(a+)+$", Event())):
        assert report.status().startswith("搜尋語法錯誤") and "停不下來" in report.status() and not report.items


def test_regex_search_notices_cancel_sooner_than_keyword_search():
    """逐筆跑正規表示式比較慢，不能等 50,000 筆才檢查一次取消。"""
    from finder.search import filter_entries

    class CountingEvent:
        checks = 0

        def is_set(self):
            self.checks += 1
            return self.checks > 2

    entries = [entry_of(Item(Path(f"C:/a/{number}.txt"), False)) for number in range(10_000)]
    cancel = CountingEvent()
    assert filter_entries(entries, compile_query(r"regex:\d+\.txt$"), cancel) is None and cancel.checks == 3
