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


def test_plain_queries_keep_old_relevance_rule():
    compiled = compile_query("契變 2026")
    assert compiled.rank(entry_of(Item(Path("C:/契變 2026.xlsx"), False))) == 0
    assert compiled.rank(entry_of(Item(Path("C:/2026_契變.xlsx"), False))) == 1


def test_invalid_regex_report_explains_syntax(project):
    from finder import scan_names
    config, _ = project
    report = scan_names(config, "regex:(")
    assert report.status().startswith("搜尋語法錯誤") and not report.items
