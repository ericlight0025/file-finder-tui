"""對清單選取項目的動作：開啟、開所在資料夾、複製路徑、加入／取消最愛。

以 mixin 形式加到 FileFinderApp；檔案系統操作都交給 finder.actions／finder.favorites 在背景執行。
"""

from __future__ import annotations

from pathlib import Path

from textual import work
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList

import finder
from finder import Item, display_text
from ui.messages import FavoriteResult, IOResult
from ui.widgets import FileList



class ItemActionsMixin:
    def open_item(self, item: Item) -> None:
        self.open_worker(self.gate.generation, item.path)

    @work(thread=True, group="open")
    def open_worker(self, generation: int, path: Path) -> None:
        status = finder.open_file(path, self.opener)
        self.post_message(IOResult(generation, "open", status))

    def action_containing_folder(self) -> None:
        if isinstance(self.screen, ModalScreen) or not isinstance(self.focused, FileList):
            return
        self.remember_search()
        selected = self.focused.highlighted
        if selected is not None and selected < len(self.navigation.view.items):
            item = self.navigation.view.items[selected]
            if item is not None:
                self.open_parent_worker(self.gate.generation, item.path)

    @work(thread=True, group="open")
    def open_parent_worker(self, generation: int, path: Path) -> None:
        self.post_message(IOResult(generation, "open", finder.open_containing_folder(path, self.opener)))

    def action_copy_path(self) -> None:
        """清單有焦點時複製選取項目的完整路徑；同時送出終端機剪貼簿要求（OSC 52）。"""
        if isinstance(self.screen, ModalScreen) or not isinstance(self.focused, FileList):
            return
        self.remember_search()
        selected = self.focused.highlighted
        if selected is not None and selected < len(self.navigation.view.items):
            item = self.navigation.view.items[selected]
            if item is not None:
                self.copy_to_clipboard(str(item.path))
                self.copy_worker(self.gate.generation, item.path)

    @work(thread=True, group="open")
    def copy_worker(self, generation: int, path: Path) -> None:
        self.post_message(IOResult(generation, "open", finder.copy_path(path, self.clipboard_runner)))

    def action_favorite(self) -> None:
        if isinstance(self.screen, ModalScreen) or not isinstance(self.focused, OptionList) or self.favorites is None:
            return
        index = self.query_one(OptionList).highlighted
        if index is None or index >= len(self.navigation.view.items):
            return
        item = self.navigation.view.items[index]
        if item is None:
            return
        if self.favorite_busy:
            return
        self.favorite_busy = True
        self.save_favorite(item.path)

    @work(thread=True, group="favorites")
    def save_favorite(self, path: Path) -> None:
        try:
            added = self.favorites.toggle(path)
            status = f"已{'加入' if added else '取消'}最愛：{display_text(path)}"
        except ValueError as error:
            status = str(error)
        self.post_message(FavoriteResult(status))

    def on_favorite_result(self, message: FavoriteResult) -> None:
        self.favorite_busy = False
        if self.navigation.view.kind == "home":
            generation, cancel = self.invalidate()
            self.load_home(generation, cancel, self.active_menu, self.navigation.view.options)
        elif self.active_menu == "favorites" and self.navigation.view.kind == "search":
            # 收藏搜尋中移除項目後重新篩選，不保留已取消的收藏結果。
            self.search_changed(self.query_one("#search", Input).value)
        else:
            self.render_view()
        self.set_status(message.status)
