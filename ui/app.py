"""主畫面：組裝元件、鍵盤綁定、搜尋與瀏覽的背景工作協調。

索引生命週期在 ui/index_control.py，選取項目的動作在 ui/item_actions.py，畫面文字在 ui/status.py，
樣式在 ui/app.tcss；檔案處理全部在 finder/（只依賴標準函式庫）。
"""

from __future__ import annotations

import os
from dataclasses import replace
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable

from textual import events, on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.screen import ModalScreen
from textual.widgets import Collapsible, Input, OptionList, Select, Static, Tab, Tabs

import finder
from finder import Config, Favorites, FlatIndex, IndexProgress, IndexStore, Preferences, ScanReport, SearchOptions, display_text
from ui import status
from ui.index_control import TYPES_DEBOUNCE_SECONDS, IndexControlMixin
from ui.item_actions import ItemActionsMixin
from ui.messages import IOResult
from ui.navigation import Navigation, RequestGate, View
from ui.search_history import SearchHistoryMixin
from ui.theme import BLUE_THEME, THEME_OPTIONS
from ui.widgets import ConfirmOpen, ErrorDetails, FileList

DEBOUNCE_SECONDS = 0.25
PROGRESS_INTERVAL_SECONDS = 0.2
DOUBLE_ESCAPE_SECONDS = 0.5
SCOPE_OPTIONS = (("範圍：全部", "all"), ("目前資料夾", "current"), ("包含子資料夾", "recursive"))
SORT_OPTIONS = (("排序：相關性", "relevance"), ("名稱", "name"), ("更新時間↓", "modified"))


class FileFinderApp(IndexControlMixin, ItemActionsMixin, SearchHistoryMixin, App):
    TITLE = "File Finder"
    CSS_PATH = "app.tcss"
    BINDINGS = [
        Binding("ctrl+l", "focus_search", "搜尋", priority=True),
        Binding("escape", "escape", "上一層"),
        Binding("ctrl+q", "quit", "結束", priority=True),
        Binding("alt+left", "history_back", "上一頁", priority=True),
        Binding("alt+right", "forward", "下一頁", priority=True),
        Binding("ctrl+e", "errors", "錯誤詳情", priority=True),
        Binding("ctrl+f", "favorite", "最愛", priority=True),
        Binding("alt+1", "menu('folders')", "資料夾", priority=True),
        Binding("alt+2", "menu('favorites')", "我的最愛", priority=True),
        Binding("ctrl+tab", "next_menu", "切換分頁", priority=True),
        Binding("f5", "refresh", "更新", priority=True),
        Binding("ctrl+f5", "rebuild", "重建索引", priority=True),
        Binding("ctrl+o", "containing_folder", "所在資料夾", priority=True),
        # 不設 priority：搜尋欄內 Ctrl+K 仍是「刪除游標後文字」；清單有焦點時才複製路徑。
        Binding("ctrl+k", "copy_path", "複製路徑"),
        Binding("ctrl+r", "search_history", "最近搜尋", priority=True),
        Binding("backspace", "back", "返回", show=False),
    ]

    def __init__(self, config_path: Path, favorites_path: Path | None = None, opener: Callable[[str], None] | None = None,
                 clipboard_runner: Callable[[list[str], bytes], None] | None = None):
        super().__init__()
        for _, theme in THEME_OPTIONS:
            self.register_theme(theme)
        self.theme = BLUE_THEME.name
        self.config_path = config_path.absolute()
        self.favorites_path = favorites_path.absolute() if favorites_path else self.config_path.with_name("favorites.json")
        self.configuration_error = ""
        self.config: Config | None = None
        self.favorites: Favorites | None = None
        self.preferences = Preferences(self.config_path.with_name("preferences.json"))
        self.extensions: tuple[str, ...] = ()
        # 分頁各自保留搜尋文字、選取位置及瀏覽歷史。
        self.active_menu = "folders"
        self.navigations = {"folders": Navigation(), "favorites": Navigation()}
        self.navigation = self.navigations[self.active_menu]
        self.menu_inputs = {"folders": "", "favorites": ""}
        self.gate = RequestGate()
        self.index = FlatIndex(IndexStore(self.config_path.with_name(".file-finder-flat-index.sqlite3")))
        self.index_sequence = 0
        self.index_cancel = Event()
        self.index_progress: IndexProgress | None = None
        self.indexing = False  # 背景重掃是否進行中（含尚未處理完的完成訊息）
        self.last_partial_refresh = 0.0
        self.debounce_timer = None
        self.types_timer = None
        self.history_timer = None
        self.search_history: tuple[str, ...] = self.preferences.history
        self.favorite_busy = False
        self.last_escape_at: float | None = None
        self.opener = opener or getattr(os, "startfile", None)
        self.clipboard_runner = clipboard_runner

    def compose(self) -> ComposeResult:
        with Horizontal(id="menu-bar"):
            yield Tabs(Tab("資料夾", id="folders"), Tab("★ 我的最愛", id="favorites"), active="folders", id="menu", disabled=True)
            yield Select([(label, theme.name) for label, theme in THEME_OPTIONS], value=BLUE_THEME.name,
                         allow_blank=False, compact=True, id="theme-select", tooltip="切換主題")
        yield Input(placeholder="搜尋名稱；空白分隔的關鍵字須全部符合…", id="search", select_on_focus=False)
        with Horizontal(id="search-tools"):
            yield Select(SCOPE_OPTIONS, value="all", allow_blank=False, compact=True,
                         id="scope-select", disabled=True, tooltip="進入資料夾後可限制搜尋範圍")
            yield Input(placeholder="類型：空白＝全部", id="types", select_on_focus=False, disabled=True,
                        tooltip="要建立索引的副檔名，以空白分隔，例如 java sql txt md；修改後自動保存並重建索引")
            yield Select(SORT_OPTIONS, value="relevance", allow_blank=False, compact=True,
                         id="sort-select", disabled=True, tooltip="資料夾仍在前；時間以索引為準，F5 核對")
        yield Static("", id="location", markup=False)
        yield FileList(id="results", markup=False)
        # 狀態持續更新，說明區預設收合以保留清單空間。
        with Collapsible(title="狀態／快捷鍵", collapsed=True, id="help"):
            yield Static("正在讀取設定與保存的索引…", id="status", markup=False)
            yield Static("↑↓／單擊 選取 | Enter／雙擊 開啟 | Ctrl+F 最愛 | Ctrl+O 所在資料夾 | Ctrl+K 複製路徑\n直接打字搜尋 | Ctrl+R 最近搜尋 | F5 更新 | Ctrl+F5 重建 | Esc 上一層／連按回首頁 | Ctrl+Q 結束", id="keys", markup=False)

    def on_mount(self) -> None:
        self.set_interval(PROGRESS_INTERVAL_SECONDS, self.refresh_search_progress)
        generation, cancel = self.gate.invalidate()
        self.initialize(generation, cancel)
        self.query_one(Input).focus()

    @on(Select.Changed, "#theme-select")
    def on_theme_changed(self, event: Select.Changed) -> None:
        if event.value in {theme.name for _, theme in THEME_OPTIONS}:
            self.theme = event.value
            self.refresh()
        event.stop()

    @on(Select.Changed, "#scope-select, #sort-select")
    def on_search_option_changed(self, event: Select.Changed) -> None:
        """條件跟著分頁及歷史保存；切換立即使上一個背景結果失效。"""
        if self.config is None:
            return
        view = self.navigation.view
        if event.select.id == "scope-select":
            if event.value not in {value for _, value in SCOPE_OPTIONS}:
                return
            if view.directory is None or (self.active_menu == "favorites" and view.kind == "home"):
                return
            view.scope = event.value
            if view.kind == "search" and view.scope != "all" and not self.navigation.history:
                self.navigation.history.append(View("browse", directory=view.directory,
                                                    scope=view.scope, options=view.options))
        else:
            view.options = replace(view.options, sort=event.value)
        event.stop()
        generation, cancel = self.invalidate()
        view.report = None
        self.restore_navigation_view(generation, cancel, refresh=True)

    def sync_search_controls(self) -> None:
        """還原選單時不觸發新的查詢，也不讓首頁誤用不存在的目前資料夾。"""
        view = self.navigation.view
        with self.prevent(Select.Changed):
            scope = self.query_one("#scope-select", Select)
            scope.value = view.scope
            scope.disabled = self.config is None or view.directory is None
            selector = self.query_one("#sort-select", Select)
            selector.value = view.options.sort
            selector.disabled = self.config is None
        self.query_one("#types", Input).disabled = self.config is None

    @work(thread=True, exclusive=True, group="io")
    def initialize(self, generation: int, cancel: Event) -> None:
        try:
            config = finder.load_config(self.config_path)
            favorites = Favorites(self.favorites_path)
            extensions = self.preferences.extensions if self.preferences.extensions is not None else config.extensions
            self.index.configure(tuple(root.path for root in config.roots), extensions, config.excludes)
            payload = (config, favorites, extensions, finder.list_home_items(config, favorites, cancel, extensions=extensions), "")
        except ValueError as error:
            payload = (None, None, (), (), str(error))
        self.post_message(IOResult(generation, "initialize", payload))

    def invalidate(self) -> tuple[int, Event]:
        self.cancel_history_timer()
        if self.debounce_timer is not None:
            self.debounce_timer.stop()
            self.debounce_timer = None
        self.workers.cancel_group(self, "io")
        return self.gate.invalidate()

    def set_input(self, value: str) -> None:
        # 程式內部清除或還原輸入，不觸發新的搜尋。
        with self.prevent(Input.Changed):
            search = self.query_one("#search", Input)
            search.value = value
            search.cursor_position = len(value)

    def set_types_input(self, value: str) -> None:
        with self.prevent(Input.Changed):
            types = self.query_one("#types", Input)
            types.value = value
            types.cursor_position = len(value)

    @on(Input.Changed, "#search")
    def on_search_input_changed(self, event: Input.Changed) -> None:
        self.menu_inputs[self.active_menu] = event.value
        self.search_changed(event.value)
        self.schedule_history(event.value.strip())

    @on(Input.Changed, "#types")
    def on_types_changed(self, event: Input.Changed) -> None:
        """停止輸入 0.8 秒後才套用，避免每打一個字就重建索引。"""
        event.stop()
        if self.types_timer is not None:
            self.types_timer.stop()
        self.types_timer = self.set_timer(TYPES_DEBOUNCE_SECONDS, lambda: self.apply_types(event.value))

    def search_changed(self, value: str) -> None:
        if self.config is None:
            return
        generation, cancel = self.invalidate()
        query = value.strip()
        if query:
            self.navigation.search(query)
            self.render_view()
            self.debounce_timer = self.set_timer(DEBOUNCE_SECONDS, lambda: self.start_search(generation, query, cancel))
        else:
            view = self.navigation.view
            if view.kind == "search" and view.directory is not None and view.scope != "all":
                # 清空局部查詢回到該資料夾，不跳到全域首頁。
                if self.navigation.history and self.navigation.history[-1].directory == view.directory:
                    self.navigation.back()
                    self.navigation.view.scope = view.scope
                    self.navigation.view.options = view.options
                else:
                    self.navigation.view = View("browse", directory=view.directory,
                                                scope=view.scope, options=view.options)
                self.restore_navigation_view(generation, cancel, refresh=True)
                return
            options = view.options
            self.navigation.home()
            self.navigation.view.options = options
            self.render_view()
            self.load_home(generation, cancel, self.active_menu, options)

    def start_search(self, generation: int, query: str, cancel: Event) -> None:
        self.debounce_timer = None
        if self.gate.accepts(generation):
            self.navigation.view.search_started = monotonic()
            self.refresh_search_progress()
            view = self.navigation.view
            self.search_worker(generation, query, cancel, self.active_menu,
                               view.directory, view.scope, view.options)

    def refresh_search_progress(self) -> None:
        view = self.navigation.view
        if view.kind != "search" or view.report is not None or view.search_started is None:
            return
        elapsed = max(0.0, monotonic() - view.search_started)
        self.set_status(f"正在搜尋…耗時 {elapsed:.1f} 秒")

    @work(thread=True, exclusive=True, group="io")
    def search_worker(self, generation: int, query: str, cancel: Event, menu: str,
                      directory: Path | None = None, scope: str = "all", options: SearchOptions = SearchOptions()) -> None:
        roots = tuple(root.path for root in self.config.roots)
        if directory is not None and scope != "all":
            report = finder.search_index(self.index, query, cancel, options=options, directory=directory,
                                         recursive=scope == "recursive", roots=roots)
        elif menu == "favorites":
            report = finder.search_favorites(self.favorites, query, cancel, options=options, extensions=self.extensions)
        else:
            report = finder.search_index(self.index, query, cancel, options=options, roots=roots)
        self.post_message(IOResult(generation, "search", report))

    @work(thread=True, exclusive=True, group="io")
    def load_home(self, generation: int, cancel: Event, menu: str, options: SearchOptions = SearchOptions()) -> None:
        self.post_message(IOResult(generation, "home", finder.list_home_items(self.config, self.favorites, cancel, menu, options=options, extensions=self.extensions)))

    @work(thread=True, exclusive=True, group="io")
    def load_folder(self, generation: int, directory: Path, cancel: Event, options: SearchOptions = SearchOptions()) -> None:
        self.post_message(IOResult(generation, "browse", finder.browse_folder(directory, cancel, options=options, extensions=self.extensions)))

    @on(IOResult)
    def on_io_result(self, message: IOResult) -> None:
        if not self.gate.accepts(message.generation):
            return
        view = self.navigation.view
        if message.kind == "initialize":
            self.config, self.favorites, self.extensions, items, error = message.payload
            self.configuration_error = error
            view.items = items
            view.status = error or self.home_status(items)
            self.query_one("#search", Input).disabled = self.config is None
            self.query_one(Tabs).disabled = self.config is None
            self.set_types_input(" ".join(self.extensions))
        elif message.kind == "home":
            removed = self.update_view_items(message.payload)
            view.status = self.home_status(view.items)
            if removed:
                view.status += "；原選取項目已不在清單，改選第一筆" if view.items else "；原選取項目已不在清單"
        elif message.kind in {"search", "browse"}:
            view.report = message.payload
            removed = self.update_view_items(view.report.items)
            view.status = view.report.status() if message.kind == "search" else self.browse_status(view.report)
            if removed:
                view.status += "；原選取項目已不在清單，改選第一筆" if view.items else "；原選取項目已不在清單"
        elif message.kind == "open":
            self.set_status(message.payload)
            return
        self.render_view()
        if message.kind == "initialize" and self.config:
            if self.query_one("#search", Input).value.strip():
                self.search_changed(self.query_one("#search", Input).value)
            # 背景先載入上次的索引快取（立即可搜尋），接著重掃磁碟。
            self.start_index_build(load_cache=True)
            if self.config.refresh_minutes:
                self.set_interval(self.config.refresh_minutes * 60, self.periodic_rescan)

    def update_view_items(self, items) -> bool:
        """重查或更新後依完整路徑還原選取，避免排序改變造成換檔。"""
        view = self.navigation.view
        selected = view.selected
        previous = view.items[selected] if selected is not None and 0 <= selected < len(view.items) else None
        view.items = items
        if previous is None:
            view.selected = None
            return False
        if isinstance(items, finder.EntryItems):
            view.selected = items.find(previous.path)
        else:
            key = finder.path_key(previous.path)
            view.selected = next((index for index, item in enumerate(items)
                                  if item is not None and finder.path_key(item.path) == key), None)
        if view.selected is None:
            view.selected = 0 if items else None
            return True
        return False

    def index_status(self) -> str:
        return status.index_status(self.index.state(), self.index_progress)

    def home_status(self, items) -> str:
        return status.home_status(items, self.active_menu, self.favorites, self.extensions)

    @staticmethod
    def browse_status(report: ScanReport) -> str:
        return status.browse_status(report)

    def set_status(self, text: str) -> None:
        self.navigation.view.status = text
        shown = "狀態：" + display_text(text, multiline=True)
        index = self.index_status()
        if index:
            shown += "\n" + index
        storage = self.index.store.error or self.index.store.warning or self.preferences.error
        if storage:
            shown += "\n" + storage
        # 結束時背景保存可能剛好回報；畫面已卸載便略過顯示更新。
        status_widgets = self.query("#status")
        if status_widgets:
            status_widgets.first(Static).update(shown)

    def render_view(self) -> None:
        view = self.navigation.view
        self.sync_search_controls()
        favorite_keys = {finder.path_key(path) for path in tuple(self.favorites.paths)} if self.favorites else set()
        kind, menu = view.kind, self.active_menu

        format_item = status.item_formatter(kind, menu, favorite_keys)
        results = self.query_one(FileList)
        results.set_items(view.items, format_item, 2 if kind == "browse" else 3, view.selected)
        view.selected = results.highlighted
        scope = "我的最愛名稱" if self.active_menu == "favorites" else "設定的根目錄"
        if view.directory is not None and view.scope != "all":
            scope = f"{'目前資料夾' if view.scope == 'current' else '包含子資料夾'}：{display_text(view.directory)}"
        location = display_text(view.directory) if view.kind == "browse" else (f"搜尋：{display_text(view.query)}（{scope}；關鍵字全部符合）" if view.kind == "search" else "")
        location_widget = self.query_one("#location", Static)
        location_widget.update(location)
        location_widget.display = bool(location)
        self.set_status(view.status)

    @on(OptionList.OptionHighlighted, "#results")
    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        self.navigation.view.selected = event.option_index

    async def on_event(self, event: events.Event) -> None:
        # 即使快捷鍵由元件攔截，也能辨認「連續」兩次 Esc；其他操作會取消連按。
        if isinstance(event, (events.Key, events.MouseDown, events.Paste)):
            if not isinstance(event, events.Key) or event.key != "escape":
                self.last_escape_at = None
        await super().on_event(event)

    def on_key(self, event: events.Key) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.focused is not None and self.focused.id == "types":
            return
        if any(selector.has_focus_within for selector in self.query(Select)):
            return
        if isinstance(self.focused, (Input, Tabs)) and event.key in {"down", "up"}:
            self.remember_search()
            results = self.query_one(FileList)
            results.focus()
            if event.key == "down":
                results.action_first()
            else:
                results.action_last()
            event.stop()
            event.prevent_default()
        elif event.is_printable and "+" not in event.key and not isinstance(self.focused, Input):
            # 清單或分頁取得焦點時，第一個字就送入同一個搜尋欄，不能遺失。
            search = self.query_one("#search", Input)
            if not search.disabled:
                search.focus()
                search.insert_text_at_cursor(event.character)
                event.stop()
                event.prevent_default()

    def on_paste(self, event: events.Paste) -> None:
        if isinstance(self.screen, ModalScreen) or isinstance(self.focused, Input):
            return
        if any(selector.has_focus_within for selector in self.query(Select)):
            return
        search = self.query_one("#search", Input)
        if not search.disabled:
            search.focus()
            search.insert_text_at_cursor(" ".join(event.text.splitlines()))
            event.stop()
            event.prevent_default()

    @on(Tabs.TabActivated, "#menu")
    def on_menu_activated(self, event: Tabs.TabActivated) -> None:
        self.action_menu(event.tab.id)

    def action_menu(self, menu: str) -> None:
        if isinstance(self.screen, ModalScreen) or self.config is None or menu == self.active_menu:
            return
        if menu not in self.navigations:
            return
        self.menu_inputs[self.active_menu] = self.query_one("#search", Input).value
        generation, cancel = self.invalidate()
        self.active_menu = menu
        self.navigation = self.navigations[menu]
        with self.prevent(Tabs.TabActivated):
            self.query_one(Tabs).active = menu
        self.restore_navigation_view(generation, cancel)
        self.set_input(self.menu_inputs[menu])
        self.query_one("#search", Input).focus()

    def action_next_menu(self) -> None:
        self.action_menu("favorites" if self.active_menu == "folders" else "folders")

    @on(OptionList.OptionSelected, "#results")
    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        view = self.navigation.view
        if event.option_index >= len(view.items):
            return
        item = view.items[event.option_index]
        if item is None:
            return
        view.selected = event.option_index
        self.remember_search()
        if item.is_dir:
            generation, cancel = self.invalidate()
            self.navigation.enter(item.path)
            self.set_input("")
            self.render_view()
            self.query_one(FileList).focus()
            self.load_folder(generation, item.path, cancel, self.navigation.view.options)
        else:
            # 不以副檔名推測安全性；所有檔案均先確認，取消為預設。
            self.push_screen(ConfirmOpen(item.path), lambda confirmed: self.open_item(item) if confirmed else None)

    def action_focus_search(self) -> None:
        if not isinstance(self.screen, ModalScreen):
            self.query_one("#search", Input).focus()

    def action_escape(self) -> None:
        """單次退回一個瀏覽層級；0.5 秒內連按兩次才直接回分頁首頁。"""
        if isinstance(self.screen, ModalScreen):
            return
        now = monotonic()
        if self.last_escape_at is not None and now - self.last_escape_at <= DOUBLE_ESCAPE_SECONDS:
            self.last_escape_at = None
            self.action_home()
            return
        self.last_escape_at = now
        if self.config is None:
            # 等待初始化時不取消設定讀取；與原本的 Esc 行為一致。
            self.set_input("")
            return
        if self.navigation.history:
            generation, cancel = self.invalidate()
            self.navigation.back()
            self.restore_navigation_view(generation, cancel)
        elif self.navigation.view.kind == "search":
            # 搜尋清單的上一層就是目前分頁首頁，不跨到其他分頁。
            self.action_home()

    def action_home(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        if self.config is None:
            # 初始化尚未完成或設定無效時，保留目前提示與初始化工作。
            self.set_input("")
            return
        generation, cancel = self.invalidate()
        self.navigation.home()
        self.set_input("")
        self.render_view()
        if self.config and self.favorites:
            self.load_home(generation, cancel, self.active_menu, self.navigation.view.options)
        self.query_one("#search", Input).focus()

    def action_back(self) -> None:
        if isinstance(self.screen, ModalScreen) or not isinstance(self.focused, OptionList):
            return
        self.action_history_back()

    def action_history_back(self) -> None:
        if isinstance(self.screen, ModalScreen) or self.config is None:
            return
        if not self.navigation.history:
            self.set_status("沒有可返回的瀏覽畫面；連按兩次 Esc 可返回分頁首頁")
            return
        generation, cancel = self.invalidate()
        self.navigation.back()
        self.restore_navigation_view(generation, cancel)

    def action_forward(self) -> None:
        if isinstance(self.screen, ModalScreen) or self.config is None:
            return
        if not self.navigation.forward_history:
            self.set_status("沒有可前進的瀏覽畫面。")
            return
        generation, cancel = self.invalidate()
        self.navigation.forward()
        self.restore_navigation_view(generation, cancel)

    def restore_navigation_view(self, generation: int, cancel: Event, refresh: bool = False) -> None:
        view = self.navigation.view
        self.set_input(view.query)
        self.render_view()
        if view.kind == "browse":
            # 重新呈現同一份共用索引；只有未完整掃過或按 F5 才讀取磁碟。
            self.load_folder(generation, view.directory, cancel, view.options)
        elif view.kind == "home":
            self.load_home(generation, cancel, self.active_menu, view.options)
        elif view.report is None or refresh:
            view.report = None
            self.start_search(generation, view.query, cancel)

    def current_errors(self) -> tuple[str, ...]:
        view = self.navigation.view
        if view.report is not None:
            return tuple(view.report.errors) + tuple(view.report.index_errors)
        if view.kind == "home":
            errors = [item.error for item in view.items if item is not None and item.error]
            if self.favorites and self.favorites.error:
                errors.append(self.favorites.error)
            if self.configuration_error:
                errors.append(self.configuration_error)
            return tuple(errors)
        return ()

    def action_errors(self) -> None:
        if isinstance(self.screen, ModalScreen):
            return
        errors = self.current_errors()
        if errors:
            self.push_screen(ErrorDetails(errors))
        else:
            self.set_status("目前畫面沒有讀取錯誤。")

    def action_quit(self) -> None:
        self.invalidate()
        self.index_cancel.set()
        self.gate.cancel.set()
        self.exit()

    def on_unmount(self) -> None:
        self.index_cancel.set()
        self.gate.cancel.set()
