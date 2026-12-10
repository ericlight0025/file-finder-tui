"""搜尋歷史：最多 10 筆、最新在前、去重、保存與還原，以及 Ctrl+R 介面。只使用暫存資料。"""

import asyncio
import json

from textual.widgets import Input, OptionList

import finder
import ui.search_history
from finder.history import MAX_QUERY_LENGTH, add_query, clean_query, normalize_history, remove_query
from main import FileFinderApp, HistoryPicker


async def wait_until(predicate):
    async with asyncio.timeout(5):
        while not predicate():
            await asyncio.sleep(0.01)


def test_newest_first_deduplicated_and_limited_to_ten():
    history = ()
    for number in range(12):
        history = add_query(history, f"query {number}")
    assert len(history) == 10
    assert history[0] == "query 11" and history[-1] == "query 2"
    # 再次搜尋舊的查詢：移到最前面，不重複。
    history = add_query(history, "QUERY  5")
    assert history[0] == "QUERY 5" and len(history) == 10
    assert sum(item.casefold() == "query 5" for item in history) == 1
    # 全形與半形視為同一筆。
    assert add_query(("ＳＱＬ 契變",), "sql 契變") == ("sql 契變",)


def test_blank_long_and_control_queries_are_not_recorded():
    assert add_query(("a",), "   ") == ("a",)
    assert add_query(("a",), "x" * (MAX_QUERY_LENGTH + 1)) == ("a",)
    assert add_query(("a",), "bad\x1b[2J") == ("a",)
    assert clean_query("  契變   2026 ") == "契變 2026"
    assert remove_query(("a", "B", "c"), "b") == ("a", "c")


def test_saved_history_is_validated_on_load():
    assert normalize_history("not a list") == ()
    values = ["a", "A", 3, None, "", "b\x00", *[f"q{n}" for n in range(20)]]
    assert normalize_history(values) == ("a", *[f"q{n}" for n in range(9)])


def test_preferences_keep_types_and_history_together(tmp_path):
    file = tmp_path / "preferences.json"
    preferences = finder.Preferences(file)
    preferences.save_extensions(("sql",))
    preferences.save_history(("契變 2026", "order"))
    loaded = finder.Preferences(file)
    assert loaded.extensions == ("sql",) and loaded.history == ("契變 2026", "order")
    # 只保存歷史時，未設定的類型仍沿用 config.json（不寫 extensions 鍵）。
    other = tmp_path / "other.json"
    finder.Preferences(other).save_history(("x",))
    assert json.loads(other.read_text(encoding="utf-8")) == {"history": ["x"]}
    assert finder.Preferences(other).extensions is None
    # 歷史格式錯誤只略過歷史，不影響類型。
    file.write_text(json.dumps({"extensions": ["md"], "history": "broken"}), encoding="utf-8")
    broken = finder.Preferences(file)
    assert broken.extensions == ("md",) and broken.history == () and not broken.error


def test_ui_records_after_idle_or_using_results_and_restores_after_restart(project, monkeypatch):
    config, file = project
    (config.roots[0].path / "契變報告.sql").touch()
    (config.roots[0].path / "order.java").touch()
    monkeypatch.setattr(ui.search_history, "HISTORY_IDLE_SECONDS", 0.2)

    async def first_run():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            search = app.query_one("#search", Input)
            # 打字中途的半個關鍵字不記錄；停下來才記錄最後的查詢。
            search.value = "契"
            await pilot.pause(0.05)
            search.value = "契變"
            await wait_until(lambda: app.search_history == ("契變",))
            # 從搜尋欄移到結果清單，立即記錄。
            app.set_input("order")
            app.search_changed("order")
            await wait_until(lambda: app.navigation.view.report is not None)
            search.focus()
            await pilot.press("down")
            assert app.search_history == ("order", "契變")
            await wait_until(lambda: finder.Preferences(file.with_name("preferences.json")).history == ("order", "契變"))

    async def second_run():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            assert app.search_history == ("order", "契變")
            # Ctrl+R 開啟最近搜尋，第二筆按 Enter 套用並執行搜尋。
            await pilot.press("ctrl+r")
            await wait_until(lambda: isinstance(app.screen, HistoryPicker))
            await pilot.press("down", "enter")
            await wait_until(lambda: app.navigation.view.report is not None and app.navigation.view.query == "契變")
            assert app.query_one("#search", Input).value == "契變"
            assert app.navigation.view.report.total == 1
            assert app.search_history == ("契變", "order")
            # Delete 刪除一筆，Esc 關閉後保存。
            await pilot.press("ctrl+r")
            await wait_until(lambda: isinstance(app.screen, HistoryPicker))
            await pilot.press("down", "delete")
            assert app.screen.query_one("#history-list", OptionList).option_count == 1
            await pilot.press("escape")
            await wait_until(lambda: not isinstance(app.screen, HistoryPicker))
            assert app.search_history == ("契變",)
            await wait_until(lambda: finder.Preferences(file.with_name("preferences.json")).history == ("契變",))

    asyncio.run(first_run())
    asyncio.run(second_run())


def test_escape_before_idle_does_not_record_partial_query(project, monkeypatch):
    _, file = project
    monkeypatch.setattr(ui.search_history, "HISTORY_IDLE_SECONDS", 0.3)

    async def scenario():
        app = FileFinderApp(file)
        async with app.run_test(size=(110, 40)) as pilot:
            await wait_until(lambda: app.config is not None and app.index.state().ready and not app.indexing)
            app.query_one("#search", Input).value = "半個"
            await pilot.pause(0.05)
            await pilot.press("escape")
            await pilot.pause(0.5)
            assert app.search_history == ()
            # 沒有歷史時也能開啟，顯示提示且不當機。
            await pilot.press("ctrl+r")
            await wait_until(lambda: isinstance(app.screen, HistoryPicker))
            await pilot.press("enter", "escape")
            await wait_until(lambda: not isinstance(app.screen, HistoryPicker))

    asyncio.run(scenario())
