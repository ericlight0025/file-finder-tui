"""搜尋歷史的介面流程：何時記錄查詢、Ctrl+R 開啟「最近搜尋」、背景保存到 preferences.json。

以 mixin 形式加到 FileFinderApp；清單規則在 finder.history，檔案讀寫在 finder.Preferences。
"""

from __future__ import annotations

from textual import work
from textual.screen import ModalScreen
from textual.widgets import Input

import finder
from ui.messages import IOResult
from ui.widgets import HistoryPicker

# 停止輸入 2 秒才記錄，避免把打字中途的半個關鍵字存進歷史。
HISTORY_IDLE_SECONDS = 2.0


class SearchHistoryMixin:
    def schedule_history(self, query: str) -> None:
        self.cancel_history_timer()
        if query:
            self.history_timer = self.set_timer(HISTORY_IDLE_SECONDS, lambda: self.remember_query(query))

    def cancel_history_timer(self) -> None:
        if self.history_timer is not None:
            self.history_timer.stop()
            self.history_timer = None

    def remember_search(self) -> None:
        """使用者開始使用搜尋結果（移到清單、開啟、複製路徑等）時，立即記錄目前的查詢。"""
        view = self.navigation.view
        if view.kind == "search" and view.query:
            self.remember_query(view.query)

    def remember_query(self, query: str) -> None:
        self.cancel_history_timer()
        if self.config is None:
            return
        history = finder.add_query(self.search_history, query)
        if history != self.search_history:
            self.search_history = history
            self.save_history(history)

    @work(thread=True, group="preferences")
    def save_history(self, history: tuple[str, ...]) -> None:
        try:
            self.preferences.save_history(history)
        except ValueError as error:
            self.post_message(IOResult(self.gate.generation, "open", str(error)))

    def action_search_history(self) -> None:
        if isinstance(self.screen, ModalScreen) or self.config is None:
            return
        self.remember_search()
        self.push_screen(HistoryPicker(self.search_history), self.history_picked)

    def history_picked(self, result: tuple[str | None, tuple[str, ...]] | None) -> None:
        if result is None:
            return
        query, remaining = result
        if remaining != self.search_history:
            self.search_history = remaining
            self.save_history(remaining)
        search = self.query_one("#search", Input)
        search.focus()
        if query is not None:
            # 經由一般輸入流程觸發搜尋，與手動輸入完全相同；同時把它移到歷史最前面。
            search.value = query
            search.cursor_position = len(query)
            self.remember_query(query)
