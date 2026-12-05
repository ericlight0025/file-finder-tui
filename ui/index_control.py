"""索引協調：背景載入快取、重掃（F5／Ctrl+F5／定期）、類型框變更，以及把結果回報到畫面。

以 mixin 形式加到 FileFinderApp；只處理索引的生命週期，不處理搜尋或畫面排版。
"""

from __future__ import annotations

from threading import Event
from time import monotonic

from textual import work
from textual.screen import ModalScreen

import finder
from finder import IndexProgress
from ui.messages import IndexEvent, IOResult

TYPES_DEBOUNCE_SECONDS = 0.8


class IndexControlMixin:
    def apply_types(self, text: str) -> None:
        self.types_timer = None
        extensions = finder.normalize_extensions(text)
        if self.config is None or extensions == self.extensions:
            return
        self.extensions = extensions
        self.save_types(extensions)
        if self.index.configure(tuple(root.path for root in self.config.roots), extensions, self.config.excludes):
            self.start_index_build(load_cache=True)
        generation, cancel = self.invalidate()
        self.navigation.view.report = None
        self.restore_navigation_view(generation, cancel, refresh=True)

    @work(thread=True, group="preferences")
    def save_types(self, extensions: tuple[str, ...]) -> None:
        try:
            self.preferences.save_extensions(extensions)
        except ValueError as error:
            self.post_message(IOResult(self.gate.generation, "open", str(error)))

    def start_index_build(self, load_cache: bool = False, clear: bool = False) -> None:
        """取消上一次重掃，開始新的背景重掃；舊重掃的進度與結果一律丟棄。"""
        self.index_cancel.set()
        self.index_cancel = Event()
        self.index_sequence += 1
        self.index_progress = None
        self.indexing = True
        self.build_index(self.index_sequence, self.index_cancel, load_cache, clear)
        self.set_status(self.navigation.view.status)

    @work(thread=True, group="index")
    def build_index(self, sequence: int, cancel: Event, load_cache: bool, clear: bool) -> None:
        if clear:
            self.index.clear()
        if load_cache and self.index.load_cache(cancel):
            self.post_message(IndexEvent(sequence, "loaded"))

        def progress(snapshot: IndexProgress) -> None:
            self.post_message(IndexEvent(sequence, "progress", snapshot))

        result = self.index.rebuild(cancel, progress)
        complete = result is not None and result.complete
        self.post_message(IndexEvent(sequence, "built" if complete else "stopped", result))

    def periodic_rescan(self) -> None:
        """每隔設定的分鐘數在背景重掃；正在重掃時不重複開始。"""
        if self.config is not None and not self.index.state().building:
            self.start_index_build()

    def on_index_event(self, message: IndexEvent) -> None:
        if message.sequence != self.index_sequence:
            return
        if message.kind == "progress":
            self.index_progress = message.payload
            view = self.navigation.view
            # 第一次建立索引時，搜尋結果每秒依目前已掃到的部分更新一次。
            if (view.kind == "search" and view.report is not None and view.report.indexing
                    and self.debounce_timer is None and monotonic() - self.last_partial_refresh >= 1.0):
                self.last_partial_refresh = monotonic()
                generation, cancel = self.invalidate()
                self.restore_navigation_view(generation, cancel, refresh=True)
            else:
                self.set_status(view.status)
            return
        self.index_progress = None
        if message.kind == "loaded":
            # 快取載入完成：目前若在搜尋就用快取重查一次，背景重掃繼續進行。
            if self.navigation.view.kind == "search" and self.debounce_timer is None:
                generation, cancel = self.invalidate()
                self.restore_navigation_view(generation, cancel, refresh=True)
            return
        self.indexing = False
        if message.kind == "stopped":
            self.set_status(self.navigation.view.status)
            return
        # 使用者還在輸入（debounce 尚未到期）時不插隊；到期後的搜尋本來就會用新索引。
        if self.navigation.view.kind == "search" and self.debounce_timer is None:
            # 索引換新後重查目前條件，並依完整路徑還原選取。
            generation, cancel = self.invalidate()
            self.restore_navigation_view(generation, cancel, refresh=True)
        else:
            self.set_status(self.navigation.view.status)

    def action_refresh(self) -> None:
        """F5：立即在背景重掃索引；瀏覽畫面同時重新讀取目前資料夾。"""
        if isinstance(self.screen, ModalScreen) or self.config is None:
            return
        self.start_index_build()
        generation, cancel = self.invalidate()
        self.navigation.view.report = None
        self.restore_navigation_view(generation, cancel, refresh=True)

    def action_rebuild(self) -> None:
        """Ctrl+F5：清除本程式的索引快取與記憶體索引，再完整重建；不刪除任何搜尋檔案。"""
        if isinstance(self.screen, ModalScreen) or self.config is None:
            return
        generation, cancel = self.invalidate()
        self.start_index_build(clear=True)
        self.navigation.view.report = None
        self.set_status("正在完整重建索引…")
        self.restore_navigation_view(generation, cancel, refresh=True)
