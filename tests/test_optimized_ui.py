"""驗證虛擬清單、誤開防護與啟動後索引核對。"""

import asyncio
import json
from pathlib import Path
from threading import Event

from textual.widgets import Collapsible, Input, Select, Static
from textual.color import Color

import finder
import finder.index
import finder.scanner
from finder import Item
from main import ConfirmOpen, FileFinderApp, FileList, THEME_OPTIONS, View


async def wait_until(predicate):
    async with asyncio.timeout(5):
        while not predicate():
            await asyncio.sleep(0.01)


def test_status_update_after_widget_unmount_is_safe(project):
    """畫面已移除後，背景保存回報不可因找不到狀態元件而當機。"""
    _, file = project

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test() as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            await app.query_one("#status", Static).remove()
            app.set_status("背景保存完成")
            await pilot.pause()

    asyncio.run(scenario())


def test_status_shows_transient_index_lock_until_saved(project):
    """暫時鎖定只提示待重試，不顯示成已停用保存；保存成功後提示消失。"""
    _, file = project

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test() as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            app.index.store.warning = "索引快取暫時被鎖定，稍後重試"
            app.set_status("準備搜尋")
            shown = str(app.query_one("#status", Static).render())
            assert "暫時被鎖定" in shown and "已改用記憶體索引" not in shown
            app.index.store.warning = ""
            app.set_status("準備搜尋")
            assert "暫時被鎖定" not in str(app.query_one("#status", Static).render())
            await pilot.pause()

    asyncio.run(scenario())


def test_theme_dropdown_changes_palette_without_resetting_view(project, monkeypatch):
    """下拉切換三套主題，畫面內容與搜尋文字不重設。"""
    config, file = project
    # 模擬彩色終端啟動，避免 NO_COLOR 把主題轉成灰階。
    monkeypatch.delenv("NO_COLOR", raising=False)
    root = config.roots[0].path
    item = Item(root / "report.txt", False, modified_at=1700000000)

    async def scenario():
        app = FileFinderApp(file)
        assert not app.no_color
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            selector = app.query_one("#theme-select", Select)
            assert selector.value == THEME_OPTIONS[0][1].name
            app.set_input("report")
            app.navigation.view = View("browse", directory=root, items=(item,))
            app.render_view()
            results = app.query_one(FileList)
            for index in (1, 2, 0):
                assert await pilot.click("#theme-select SelectCurrent")
                await pilot.press("home", *(["down"] * index), "enter")
                await pilot.pause()
                theme = THEME_OPTIONS[index][1]
                assert app.theme == theme.name
                assert app.screen.styles.background == Color.parse(theme.background)
                assert results.styles.background == Color.parse(theme.surface)
                selected_style = results.get_visual_style("option-list--option", "option-list--option-highlighted").rich_style
                assert selected_style.bgcolor.get_truecolor() == tuple(Color.parse(theme.variables["block-cursor-background"]).rgb)
                assert not selected_style.bold
                assert app.query_one(Input).value == "report"
                assert results.items == (item,) and results.highlighted == 0
                assert app.navigation.view.directory == root
                assert app.query_one("#help", Collapsible).collapsed
            # 下拉選單可縮入較窄視窗，且不擋住分頁。
            await pilot.resize_terminal(70, 30)
            await pilot.pause()
            assert selector.region.right <= app.screen.size.width
            assert app.query_one("#menu").region.right <= selector.region.x

    asyncio.run(scenario())


def test_help_starts_collapsed_and_can_toggle(project):
    """說明預設隱藏，展開後顯示最新狀態，並可再次收合。"""
    _, file = project

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            help_panel = app.query_one("#help", Collapsible)
            await pilot.pause()
            assert help_panel.collapsed
            assert app.query_one("#keys").region.height == 0
            assert await pilot.click("#help > CollapsibleTitle")
            await pilot.pause()
            assert not help_panel.collapsed
            assert app.query_one("#status").region.height > 0
            assert app.query_one("#keys").region.height > 0
            assert await pilot.click("#help > CollapsibleTitle")
            await pilot.pause()
            assert help_panel.collapsed

    asyncio.run(scenario())


def test_name_and_modified_time_share_row_after_resize(project):
    """長中文檔名截斷後，時間緊接固定寬名稱欄，縮放時保持對齊。"""
    config, file = project
    root = config.roots[0].path
    item = Item(root / ("很長的中文檔案名稱" * 8 + ".txt"), False, modified_at=1700000000)

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            app.navigation.view = View("browse", directory=root, items=(item,))
            app.render_view()
            results = app.query_one(FileList)
            for width in (110, 70):
                await pilot.resize_terminal(width, 40)
                await pilot.pause()
                line = results.render_line(0).text
                assert "很長" in line and "…" in line
                assert line.rstrip().endswith(f"更新：{item.modified_text}")
                from rich.cells import cell_len
                available = results.scrollable_content_region.width - 2
                expected_name_width = min(36, available - cell_len(f"更新：{item.modified_text}") - 2)
                assert cell_len(line.split("更新：", 1)[0]) == 1 + expected_name_width + 2
                assert results.row_height == 2

    asyncio.run(scenario())


def test_large_list_formats_only_visible_items_and_keeps_last_item_reachable(project):
    config, file = project
    root = config.roots[0].path
    target = root / "last.txt"
    target.touch()
    items = tuple(Item(root / f"item{number:05}.txt", False) for number in range(20000)) + (Item(target, False),)
    opened = []

    async def scenario():
        app = FileFinderApp(file, opener=opened.append)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            app.navigation.view = View("browse", directory=root, items=items)
            app.render_view()
            results = app.query_one(FileList)
            assert results.option_count == 20001
            await pilot.pause()
            assert len(results.option_cache) < 128
            assert results.virtual_size.height == 20001 * 2
            results.focus()
            await pilot.press("end")
            assert results.highlighted == 20000
            await pilot.pause()
            assert "last.txt" in "".join(results.render_line(y).text for y in range(results.scrollable_content_region.height))
            assert len(results.option_cache) < 128
            await pilot.press("pageup")
            assert results.highlighted < 20000
            await pilot.press("end", "enter")
            assert isinstance(app.screen, ConfirmOpen)
            assert not opened
            await pilot.click("#confirm")
            await wait_until(lambda: bool(opened))
            assert opened == [str(target)]
            await pilot.press("ctrl+l")
            assert isinstance(app.focused, Input)

    asyncio.run(scenario())


def test_single_click_does_not_execute_and_double_click_still_confirms(project):
    config, file = project
    root = config.roots[0].path
    executable = root / "run.exe"
    executable.touch()
    opened = []

    async def scenario():
        app = FileFinderApp(file, opener=opened.append)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            await pilot.press("down", "enter")
            await wait_until(lambda: app.navigation.view.report is not None)
            assert await pilot.click("#results", offset=(5, 1))
            assert not isinstance(app.screen, ConfirmOpen) and not opened
            assert await pilot.double_click("#results", offset=(5, 1))
            assert isinstance(app.screen, ConfirmOpen)
            assert not opened
            await pilot.press("escape")
            await pilot.press("ctrl+o")
            await wait_until(lambda: bool(opened))
            assert opened == [str(root)]

    asyncio.run(scenario())


def test_f5_rescans_index_and_ctrl_f5_clears_cache(project, monkeypatch):
    """F5 立即重掃所有根目錄並更新結果；Ctrl+F5 先清除快取紀錄再完整重建。"""
    config, file = project
    for root in config.roots:
        (root.path / "report.txt").touch()
    calls = []
    original = finder.scanner.os.scandir

    def counted(path):
        calls.append(Path(path))
        return original(path)

    monkeypatch.setattr(finder.scanner.os, "scandir", counted)
    cleared = []
    original_clear = finder.IndexStore.clear
    monkeypatch.setattr(finder.IndexStore, "clear", lambda self: (cleared.append(True), original_clear(self))[1])

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            app.query_one(Input).value = "report"
            await wait_until(lambda: app.navigation.view.report is not None and app.navigation.view.report.total == 3)
            calls.clear()
            (config.roots[1].path / "report-new.txt").touch()
            await pilot.press("f5")
            await wait_until(lambda: not app.indexing and app.navigation.view.report is not None
                             and app.navigation.view.report.total == 4)
            assert {root.path for root in config.roots} <= set(calls)
            assert not cleared
            await pilot.press("ctrl+f5")
            await wait_until(lambda: bool(cleared) and not app.indexing and app.navigation.view.report is not None
                             and app.navigation.view.report.total == 4)

    asyncio.run(scenario())


def test_restart_uses_cache_then_background_rescan_updates_current_query(project, monkeypatch):
    """重開時先用快取（立即可搜尋），背景重掃完成後自動更新目前的搜尋結果。"""
    config, file = project
    root = config.roots[0].path
    child = root / "child"
    child.mkdir()
    store = finder.IndexStore(file.with_name(".file-finder-flat-index.sqlite3"))
    cached = finder.FlatIndex(store)
    loaded = finder.load_config(file)
    cached.configure(tuple(r.path for r in loaded.roots), loaded.extensions, loaded.excludes)
    cached.rebuild(Event())
    target = child / "new.txt"
    target.touch()
    started, release = Event(), Event()
    original = finder.index.scan

    def delayed(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(finder.index, "scan", delayed)

    async def scenario():
        app = FileFinderApp(file)
        try:
            async with app.run_test(size=(110, 40)):
                await wait_until(lambda: started.is_set() and app.config is not None)
                assert app.index.state().from_cache
                app.set_status(app.navigation.view.status)
                assert "背景重掃" in str(app.query_one("#status", Static).render())
                app.query_one(Input).value = "new"
                await wait_until(lambda: app.navigation.view.report is not None)
                assert not app.navigation.view.items
                release.set()
                await wait_until(lambda: not app.indexing and app.navigation.view.report is not None
                                 and app.navigation.view.report.total == 1)
                assert app.navigation.view.items[0].path == target
        finally:
            release.set()

    asyncio.run(scenario())


def test_periodic_rescan_picks_up_new_files(project):
    config, file = project
    data = json.loads(file.read_text(encoding="utf-8"))
    data["refresh_minutes"] = 10
    file.write_text(json.dumps(data), encoding="utf-8")

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)):
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            assert app.config.refresh_minutes == 10
            app.query_one(Input).value = "later"
            await wait_until(lambda: app.navigation.view.report is not None)
            assert app.navigation.view.report.total == 0
            (config.roots[2].path / "later.txt").touch()
            app.periodic_rescan()
            await wait_until(lambda: not app.indexing and app.navigation.view.report is not None
                             and app.navigation.view.report.total == 1)

    asyncio.run(scenario())


def test_ctrl_k_copies_full_path_only_from_list(project):
    """Ctrl+K 只在清單有焦點時複製路徑；搜尋欄裡仍是「刪除游標後文字」。"""
    config, file = project
    target = config.roots[0].path / "報告 2026.txt"
    target.touch()
    copied = []

    async def scenario():
        app = FileFinderApp(file, clipboard_runner=lambda command, data: copied.append(data))
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            search = app.query_one(Input)
            search.value = "報告"
            await wait_until(lambda: app.navigation.view.report is not None)
            search.cursor_position = 1
            await pilot.press("ctrl+k")
            assert search.value == "報" and not copied
            search.value = "報告"
            await wait_until(lambda: app.navigation.view.report is not None and app.navigation.view.report.total == 1)
            await pilot.press("down")
            await pilot.press("ctrl+k")
            await wait_until(lambda: bool(copied))
            assert copied[0].decode("utf-16-le") == "\ufeff" + str(target)
            await wait_until(lambda: "已複製路徑" in app.navigation.view.status)

    asyncio.run(scenario())
