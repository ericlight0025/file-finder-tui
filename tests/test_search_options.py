"""類型框、搜尋範圍、排序及更新選取的回歸測試；只使用暫存資料。"""

import asyncio
import json
import os
from dataclasses import replace
from threading import Event

from textual.widgets import Input, Select, Static

import finder
import finder.scanner
from finder import Favorites, Item, SearchOptions, browse_folder, build_index, scan_names, search_favorites, search_key
from main import FileFinderApp, FileList


async def wait_until(predicate, timeout=5):
    """等待真實背景工作回報，避免以固定睡眠判斷完成。"""
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.01)


def ready(app):
    return app.config is not None and app.index.state().ready and not app.indexing


def test_types_limit_indexed_files_but_keep_folders(project):
    """類型只篩選檔案；資料夾一律收錄，才能搜尋資料夾名稱並往下瀏覽。副檔名不分大小寫。"""
    config, _ = project
    root = config.roots[0].path
    (root / "report-folder").mkdir()
    for name in ("report.SQL", "report.docx", "report.Md", "report.txt"):
        (root / name).touch()
    typed = replace(config, extensions=("sql", "md"))
    report = scan_names(typed, "report")
    assert {item.name for item in report.items} == {"report-folder", "report.SQL", "report.Md"}
    # 全部類型（空白）時收錄所有檔案。
    assert scan_names(config, "report").total == 5
    # 瀏覽同樣只顯示資料夾與符合類型的檔案。
    assert {item.name for item in browse_folder(root, extensions=("sql",)).items} == {"report-folder", "report.SQL"}


def test_local_scope_uses_index_without_rescanning(project, monkeypatch):
    """目前資料夾只查直接內容、包含子資料夾才往下；都直接用記憶體索引，不再讀磁碟。"""
    config, _ = project
    directory = config.roots[0].path / "report-scope"
    child = directory / "child"
    child.mkdir(parents=True)
    direct, deep = directory / "report.sql", child / "report.sql"
    direct.touch()
    deep.touch()
    (config.roots[1].path / "report.sql").touch()
    index = build_index(config)
    monkeypatch.setattr(finder.scanner.os, "scandir", lambda *_: (_ for _ in ()).throw(AssertionError("不得重新掃描")))
    direct_report = scan_names(config, "report", index=index, directory=directory, recursive=False)
    assert {item.path for item in direct_report.items} == {direct}
    recursive_report = scan_names(config, "report", index=index, directory=directory)
    assert {item.path for item in recursive_report.items} == {direct, deep}
    assert scan_names(config, "report", index=index).total == 4


def test_scope_outside_roots_scans_only_that_folder(project, tmp_path):
    """收藏的外部資料夾不在索引內：只即時掃描該資料夾，不加入索引。"""
    config, _ = project
    outside = tmp_path / "outside"
    (outside / "child").mkdir(parents=True)
    (outside / "report.sql").touch()
    (outside / "child" / "report-deep.sql").touch()
    index = build_index(config)
    report = scan_names(config, "report", index=index, directory=outside, recursive=False)
    assert [item.name for item in report.items] == ["report.sql"]
    assert scan_names(config, "report", index=index, directory=outside).total == 2
    assert scan_names(config, "report", index=index).total == 0


def test_scoped_search_honours_cancel(project):
    config, _ = project
    root = config.roots[0].path
    for number in range(5):
        (root / f"report{number}.sql").touch()
    index = build_index(config)
    cancel = Event()
    cancel.set()
    assert scan_names(config, "report", cancel, index, directory=root).cancelled


def test_time_sort_keeps_folders_first_and_unknown_times_last(project):
    """資料夾優先不因時間排序改變，未知時間不被誤認為最新。"""
    config, _ = project
    root = config.roots[0].path
    items = (Item(root / "old-dir", True, modified_at=1),
             Item(root / "new.sql", False, modified_at=100),
             Item(root / "unknown.sql", False),
             Item(root / "old.sql", False, modified_at=2))
    ordered = sorted(items, key=lambda item: search_key("", item, "modified"))
    assert [item.name for item in ordered] == ["old-dir", "new.sql", "old.sql", "unknown.sql"]


def test_index_time_sort(project):
    config, _ = project
    root = config.roots[0].path
    for index, name in enumerate(("report-old.sql", "report-new.sql", "report-mid.sql")):
        path = root / name
        path.touch()
        os.utime(path, (100 + (2 if "new" in name else 1 if "mid" in name else 0),) * 2)
    report = scan_names(config, "report", options=SearchOptions("modified"))
    assert [item.name for item in report.items] == ["report-new.sql", "report-mid.sql", "report-old.sql"]


def test_favorites_use_same_syntax_types_and_sort(project):
    """最愛名稱搜尋支援相同語法與類型，不擴充成收藏資料夾內的全域搜尋。"""
    config, file = project
    favorites = Favorites(file.with_name("favorites.json"))
    root = config.roots[0].path
    for index, name in enumerate(("report.sql", "report-new.sql", "report.docx")):
        path = root / name
        path.touch()
        os.utime(path, (100 + index, 100 + index))
        favorites.toggle(path)
    report = search_favorites(favorites, "report ext:sql", Event(), options=SearchOptions("modified"))
    assert [item.name for item in report.items] == ["report-new.sql", "report.sql"]
    report = search_favorites(favorites, "report", Event(), extensions=("docx",))
    assert [item.name for item in report.items] == ["report.docx"]


def test_ui_refresh_retains_path_after_insert_and_reports_removed_selection(project):
    """F5 重掃後重排仍選同一檔案；原檔案消失則明確提示。"""
    config, file = project
    root = config.roots[0].path
    target = root / "z-report.sql"
    target.touch()

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(80, 30)) as pilot:
            await wait_until(lambda: ready(app))
            await pilot.press("down", "enter")
            await wait_until(lambda: app.navigation.view.report is not None)
            assert app.navigation.view.items[app.navigation.view.selected].path == target
            (root / "a-report.sql").touch()
            await pilot.press("f5")
            await wait_until(lambda: len(app.navigation.view.items) == 2 and app.navigation.view.report is not None)
            assert app.navigation.view.selected == 1
            assert app.navigation.view.items[1].path == target
            target.unlink()
            await pilot.press("f5")
            await wait_until(lambda: len(app.navigation.view.items) == 1 and app.navigation.view.report is not None)
            assert "原選取項目已不在清單" in app.navigation.view.status

    asyncio.run(scenario())


def test_changing_sort_discards_running_result_for_same_query(project, monkeypatch):
    """即使文字未改，切換排序也不能被上一個慢查詢覆蓋。"""
    config, file = project
    target = config.roots[0].path / "report.sql"
    target.touch()
    started, release, finished = Event(), Event(), Event()
    original = finder.search_index

    def slow_scan(index, query, cancel, **kwargs):
        if kwargs.get("options", SearchOptions()).sort == "modified":
            return original(index, query, cancel, **kwargs)
        started.set()
        release.wait(5)
        finished.set()
        return finder.ScanReport((Item(target.with_suffix(".docx"), False),), 1)

    monkeypatch.setattr(finder, "search_index", slow_scan)

    async def scenario():
        app = FileFinderApp(file)
        try:
            async with app.run_test(size=(80, 30)) as pilot:
                await wait_until(lambda: ready(app))
                app.query_one("#search", Input).value = "report"
                await wait_until(started.is_set)
                app.query_one("#sort-select", Select).value = "modified"
                await wait_until(lambda: app.navigation.view.report is not None)
                assert [item.path for item in app.navigation.view.items] == [target]
                release.set()
                await wait_until(finished.is_set)
                await pilot.pause()
                assert [item.path for item in app.navigation.view.items] == [target]
        finally:
            release.set()

    asyncio.run(scenario())


def test_types_box_rebuilds_index_saves_and_restores(project):
    """類型框停止輸入後才套用：重建索引、保存到 preferences.json，下次啟動自動還原。"""
    config, file = project
    root = config.roots[0].path
    (root / "report.sql").touch()
    (root / "report.docx").touch()
    (root / "folder").mkdir()

    async def scenario(expect_types):
        app = FileFinderApp(file)
        async with app.run_test(size=(80, 30)) as pilot:
            await wait_until(lambda: ready(app))
            types = app.query_one("#types", Input)
            assert types.value == expect_types
            if expect_types == "":
                types.focus()
                await pilot.press(*"sql")
                await wait_until(lambda: app.extensions == ("sql",) and ready(app), timeout=8)
                # 類型框有焦點時打字不會被搬到搜尋欄。
                assert app.query_one("#search", Input).value == ""
            app.query_one("#search", Input).value = "report"
            await wait_until(lambda: app.navigation.view.report is not None and app.navigation.view.report.complete)
            assert [item.name for item in app.navigation.view.items] == ["report.sql"]
            await pilot.press("escape", "escape")
            await wait_until(lambda: app.navigation.view.kind == "home" and bool(app.navigation.view.items))
            app.query_one(FileList).focus()
            await pilot.press("enter")
            await wait_until(lambda: app.navigation.view.kind == "browse" and app.navigation.view.report is not None)
            assert {item.name for item in app.navigation.view.items} == {"folder", "report.sql"}

    asyncio.run(scenario(""))
    saved = json.loads(file.with_name("preferences.json").read_text(encoding="utf-8"))
    assert saved == {"extensions": ["sql"]}
    asyncio.run(scenario("sql"))


def test_empty_favorites_filter_does_not_claim_favorites_are_missing(project):
    """類型篩選後沒有符合的最愛時保留收藏，避免誤導使用者重新收藏。"""
    config, file = project
    path = config.roots[0].path / "report.docx"
    path.touch()
    favorites = Favorites(file.with_name("favorites.json"))
    favorites.toggle(path)

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(80, 30)) as pilot:
            await wait_until(lambda: ready(app))
            await pilot.press("alt+2")
            await wait_until(lambda: len(app.navigation.view.items) == 1)
            app.query_one("#types", Input).value = "sql"
            await wait_until(lambda: app.extensions == ("sql",) and not app.navigation.view.items, timeout=8)
            assert "目前類型篩選沒有符合的最愛" in app.navigation.view.status
            assert app.favorites.contains(path)

    asyncio.run(scenario())


def test_ui_local_scope_clear_escape_and_global_switch(project):
    """選單限制範圍；清空及單次 Esc 回資料夾，切全域後仍能找其他根目錄。"""
    config, file = project
    root = config.roots[0].path
    child = root / "child"
    child.mkdir()
    (root / "report.sql").touch()
    (child / "report-child.sql").touch()
    (config.roots[1].path / "report-other.sql").touch()

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(80, 30)) as pilot:
            await wait_until(lambda: ready(app))
            assert app.query_one("#scope-select", Select).disabled
            await pilot.press("down", "enter")
            await wait_until(lambda: app.navigation.view.report is not None)
            app.query_one("#scope-select", Select).value = "current"
            await pilot.pause()
            app.query_one("#search", Input).value = "report"
            await wait_until(lambda: app.navigation.view.kind == "search" and app.navigation.view.report is not None)
            assert [item.name for item in app.navigation.view.items] == ["report.sql"]
            app.query_one("#scope-select", Select).value = "recursive"
            await wait_until(lambda: app.navigation.view.report is not None and len(app.navigation.view.items) == 2)
            app.query_one("#search", Input).value = ""
            await wait_until(lambda: app.navigation.view.kind == "browse" and app.navigation.view.report is not None)
            assert app.navigation.view.directory == root
            app.query_one("#search", Input).value = "report"
            await wait_until(lambda: app.navigation.view.kind == "search" and app.navigation.view.report is not None)
            await pilot.press("escape")
            await wait_until(lambda: app.navigation.view.kind == "browse")
            app.query_one("#search", Input).value = "report"
            await wait_until(lambda: app.navigation.view.kind == "search" and app.navigation.view.report is not None)
            app.query_one("#scope-select", Select).value = "all"
            await wait_until(lambda: app.navigation.view.report is not None and len(app.navigation.view.items) == 3)
            assert "設定的根目錄" in str(app.query_one("#location", Static).render())

    asyncio.run(scenario())


def test_ui_sort_control_tab_isolation_and_keyboard_layout(project):
    """下拉操作不把按鍵送進搜尋；排序在兩分頁各自保存，窄視窗仍可閱讀。"""
    config, file = project
    root = config.roots[0].path
    for index, name in enumerate(("report-old.sql", "report-new.sql")):
        path = root / name
        path.touch()
        os.utime(path, (100 + index, 100 + index))

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(80, 30)) as pilot:
            await wait_until(lambda: ready(app))
            app.query_one("#search", Input).value = "report"
            await wait_until(lambda: app.navigation.view.report is not None)
            assert await pilot.click("#sort-select SelectCurrent")
            await pilot.press("home", "down", "down", "enter")
            await wait_until(lambda: app.navigation.view.options.sort == "modified" and app.navigation.view.report is not None
                             and app.navigation.view.items[0].name == "report-new.sql")
            assert app.query_one("#search", Input).value == "report"
            await pilot.press("alt+2")
            await pilot.pause()
            assert app.query_one("#sort-select", Select).value == "relevance"
            await pilot.press("alt+1")
            await pilot.pause()
            assert app.query_one("#sort-select", Select).value == "modified"
            for width, height in ((80, 30), (70, 24)):
                await pilot.resize_terminal(width, height)
                await pilot.pause()
                for widget in (*app.query("#search-tools Select"), app.query_one("#types", Input)):
                    assert widget.region.right <= width
                assert app.query_one(FileList).scrollable_content_region.height >= 4

    asyncio.run(scenario())
