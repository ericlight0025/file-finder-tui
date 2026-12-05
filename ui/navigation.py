"""瀏覽狀態：每個畫面的條件與結果、上一頁／下一頁歷史，以及使舊結果失效的請求序號。"""

from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event

from finder import Item, ScanReport, SearchOptions


@dataclass
class View:
    kind: str = "home"
    query: str = ""
    directory: Path | None = None
    items: tuple[Item | None, ...] = ()
    report: ScanReport | None = None
    status: str = "準備搜尋"
    selected: int | None = None
    search_started: float | None = None
    scope: str = "all"
    options: SearchOptions = SearchOptions()


class Navigation:
    def __init__(self):
        self.view = View()
        self.history: list[View] = []
        self.forward_history: list[View] = []

    def search(self, query: str) -> None:
        previous = self.view
        local = previous.directory is not None and previous.scope != "all"
        if local and previous.kind == "browse":
            self.history.append(replace(previous))
        elif not local:
            self.history.clear()
        self.forward_history.clear()
        self.view = View("search", query=query, directory=previous.directory,
                         scope=previous.scope, options=previous.options, status="等待輸入完成…")

    def enter(self, directory: Path) -> None:
        self.history.append(replace(self.view))
        self.forward_history.clear()
        self.view = View("browse", directory=directory, scope=self.view.scope,
                         options=self.view.options, status="正在讀取資料夾…")

    def back(self) -> bool:
        if not self.history:
            return False
        self.forward_history.append(replace(self.view))
        self.view = self.history.pop()
        return True

    def forward(self) -> bool:
        if not self.forward_history:
            return False
        self.history.append(replace(self.view))
        self.view = self.forward_history.pop()
        return True

    def home(self) -> None:
        self.history.clear()
        self.forward_history.clear()
        self.view = View()


class RequestGate:
    """在輸入改變當下使舊結果失效，不必等到 debounce 結束。"""
    def __init__(self):
        self.generation = 0
        self.cancel = Event()

    def invalidate(self) -> tuple[int, Event]:
        self.cancel.set()
        self.generation += 1
        self.cancel = Event()
        return self.generation, self.cancel

    def accepts(self, generation: int) -> bool:
        return generation == self.generation and not self.cancel.is_set()
