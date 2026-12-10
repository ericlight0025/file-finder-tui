"""畫面元件：固定列高的虛擬清單、開檔確認、錯誤清單與最近搜尋對話框。"""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path

from rich.text import Text
from textual import events
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.geometry import Region, Size
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widgets import Button, OptionList, Static
from textual.widgets.option_list import Option

from finder import display_text, remove_query


class LazyOptions(Sequence):
    """只為畫面或按鍵實際存取的項目建立 Option。"""
    def __init__(self, owner: FileList):
        self.owner = owner

    def __len__(self):
        return len(self.owner.items)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[position] for position in range(*index.indices(len(self)))]
        if index < 0:
            index += len(self)
        if not 0 <= index < len(self):
            raise IndexError(index)
        cache = self.owner.option_cache
        if index not in cache:
            item = self.owner.items[index]
            cache[index] = Option(self.owner.format_item(item) if item is not None else "", disabled=item is None)
            if len(cache) > 128:
                cache.popitem(last=False)
        cache.move_to_end(index)
        return cache[index]


class FileList(OptionList):
    """固定列高的虛擬清單，繪製成本取決於可見列數。"""
    def __init__(self, **kwargs):
        self.items = ()
        self.option_cache = OrderedDict()
        self.row_height = 4
        self.format_item = lambda item: ""
        super().__init__(**kwargs)

    def set_items(self, items, formatter, row_height, selected=None):
        self.highlighted = None
        self.items, self.format_item, self.row_height = items, formatter, row_height
        self.option_cache.clear()
        self._options = LazyOptions(self)
        self.scroll_y = 0
        self._update_lines()
        self.highlighted = selected if selected is not None and 0 <= selected < len(items) else None
        if self.highlighted is None and items:
            self.action_first()
        self.refresh()

    def _update_lines(self):
        width = max(0, self.scrollable_content_region.width)
        size = Size(width, len(self.items) * self.row_height)
        if size != self.virtual_size:
            self.virtual_size = size
            self._scroll_update(size)

    def get_content_width(self, container, viewport):
        return container.width

    def get_content_height(self, container, viewport, width):
        return len(self.items) * self.row_height

    def scroll_to_highlight(self, top=False):
        if self.highlighted is not None and self.is_mounted:
            self.scroll_to_region(Region(0, self.highlighted * self.row_height, self.scrollable_content_region.width, self.row_height), force=True, animate=False, top=top, immediate=True)

    def _move_page(self, direction):
        if self.items:
            step = max(1, self.scrollable_content_region.height // self.row_height)
            self.highlighted = max(0, min(len(self.items) - 1, (self.highlighted or 0) + direction * step))

    def render_line(self, y):
        width = self.scrollable_content_region.width
        index, offset = divmod(self.scroll_offset.y + y, self.row_height)
        if not 0 <= index < len(self.items):
            return Strip.blank(width, self.get_visual_style("option-list--option").rich_style)
        option = self.options[index]
        component = "option-list--option-disabled" if option.disabled else ("option-list--option-highlighted" if index == self.highlighted else ("option-list--option-hover" if index == self._mouse_hovering_over else ""))
        style = self.get_visual_style("option-list--option", *([component] if component else [])).rich_style
        lines = str(option.prompt).splitlines()
        line = lines[offset] if offset < len(lines) else ""
        if offset == 0 and "\t" in line:
            # 名稱欄最多 36 個終端字元寬，時間緊接其後，避免寬視窗拉大欄距。
            name, modified = line.split("\t", 1)
            available = max(0, width - 2)
            right = Text(modified, style=style)
            right.truncate(min(right.cell_len, max(0, available - 5)), overflow="ellipsis")
            left = Text(name, style=style)
            left.truncate(min(36, max(0, available - right.cell_len - 2)), overflow="ellipsis", pad=True)
            text = Text(" ", style=style, no_wrap=True, end="")
            text.append_text(left)
            text.append("  ")
            text.append_text(right)
        else:
            text = Text(" " + line, style=style, no_wrap=True, overflow="ellipsis", end="")
        text.truncate(max(0, width - 1), overflow="ellipsis", pad=True)
        strip = Strip(self.app.console.render(text, self.app.console.options.update(width=max(1, width))))
        return strip.adjust_cell_length(width, style).apply_meta({"option": index})

    async def _on_click(self, event: events.Click):
        index = event.style.meta.get("option")
        if index is not None and 0 <= index < len(self.items) and self.items[index] is not None:
            self.focus()
            self.highlighted = index
            if event.chain == 2:
                self.action_select()
            event.stop()
            event.prevent_default()

    def _on_mouse_move(self, event: events.MouseMove):
        super()._on_mouse_move(event)
        index = event.style.meta.get("option")
        self.tooltip = display_text(self.items[index].name) if index is not None and 0 <= index < len(self.items) and self.items[index] is not None else None


class ConfirmOpen(ModalScreen[bool]):
    BINDINGS = [Binding("escape", "cancel", "取消")]
    DEFAULT_CSS = """
    ConfirmOpen { align: center middle; background: $background 70%; }
    ConfirmOpen > Vertical { width: 80%; height: auto; max-height: 90%; padding: 1 2; border: round $warning; background: $surface; }
    ConfirmOpen Horizontal { height: 3; align: center middle; }
    ConfirmOpen Button { margin: 0 1; }
    """

    def __init__(self, path: Path):
        super().__init__()
        self.path = path

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"將使用 Windows 關聯程式開啟此檔案。文件、腳本或捷徑都可能執行程式，請只開啟可信檔案。\n\n{display_text(self.path)}", markup=False)
            with Horizontal():
                yield Button("取消", id="cancel")
                yield Button("確認開啟", id="confirm", variant="warning")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss(event.button.id == "confirm")

    def action_cancel(self) -> None:
        self.dismiss(False)


class ErrorDetails(ModalScreen[None]):
    BINDINGS = [Binding("escape", "close", "返回")]
    DEFAULT_CSS = """
    ErrorDetails { align: center middle; background: $background 70%; }
    ErrorDetails > Vertical { width: 90%; height: 85%; padding: 1 2; border: round $warning; background: $surface; }
    ErrorDetails Static { height: auto; }
    #error-list { height: 1fr; margin: 1 0; }
    """

    def __init__(self, errors: tuple[str, ...]):
        super().__init__()
        self.errors = errors

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static(f"讀取錯誤（共 {len(self.errors)} 項）", markup=False)
            yield OptionList(*(Option(f"{index}. {display_text(error)}") for index, error in enumerate(self.errors, 1)), id="error-list", markup=False)
            yield Static("↑↓／PageUp／PageDown 捲動 | Esc 返回", markup=False)
            yield Button("返回", id="error-close")

    def on_mount(self) -> None:
        self.query_one("#error-list", OptionList).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        self.dismiss()

    def action_close(self) -> None:
        self.dismiss()


class HistoryPicker(ModalScreen[tuple[str | None, tuple[str, ...]]]):
    """最近搜尋：Enter 套用、Delete 刪除該筆、Esc 關閉；回傳（選取的查詢或 None, 剩下的歷史）。"""
    BINDINGS = [Binding("escape", "close", "關閉"), Binding("delete", "remove", "刪除")]
    DEFAULT_CSS = """
    HistoryPicker { align: center middle; background: $background 70%; }
    HistoryPicker > Vertical { width: 80%; height: auto; max-height: 90%; padding: 1 2; border: round $primary; background: $surface; }
    HistoryPicker Static { height: auto; }
    #history-list { height: auto; max-height: 14; margin: 1 0; }
    """

    def __init__(self, history: tuple[str, ...]):
        super().__init__()
        self.history = history

    def compose(self) -> ComposeResult:
        with Vertical():
            yield Static("最近搜尋（最多 10 筆，最新的在最上面）", markup=False)
            yield OptionList(*self.options(), id="history-list", markup=False)
            yield Static("↑↓ 選取 | Enter 套用 | Delete 刪除這筆 | Esc 關閉", markup=False)

    def options(self) -> list[Option]:
        if not self.history:
            return [Option("（還沒有搜尋紀錄）", disabled=True)]
        return [Option(f"{index}. {display_text(query)}") for index, query in enumerate(self.history, 1)]

    def on_mount(self) -> None:
        listing = self.query_one("#history-list", OptionList)
        listing.focus()
        if self.history:
            listing.highlighted = 0

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if 0 <= event.option_index < len(self.history):
            self.dismiss((self.history[event.option_index], self.history))

    def action_remove(self) -> None:
        listing = self.query_one("#history-list", OptionList)
        index = listing.highlighted
        if index is None or not 0 <= index < len(self.history):
            return
        self.history = remove_query(self.history, self.history[index])
        listing.clear_options()
        listing.add_options(self.options())
        if self.history:
            listing.highlighted = min(index, len(self.history) - 1)

    def action_close(self) -> None:
        self.dismiss((None, self.history))
