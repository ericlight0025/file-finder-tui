"""記憶體平面索引：整份名稱清單放在記憶體，背景重掃完成後整份換新。

只負責索引的生命週期（載入快取、重掃、換新、清除）；搜尋邏輯在 search.py。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock
from time import time
from typing import Callable

from .index_store import IndexStore, index_signature
from .models import Entry, IndexProgress
from .scanner import ScanResult, scan


@dataclass(frozen=True)
class IndexState:
    """介面顯示用的索引狀態快照。"""
    entries: int = 0
    building: bool = False
    loading: bool = False
    ready: bool = False
    from_cache: bool = False
    built_at: float | None = None
    errors: tuple[str, ...] = ()
    skipped_links: int = 0


class FlatIndex:
    def __init__(self, store: IndexStore | None = None):
        self.store = store or IndexStore(None)
        self._lock = Lock()
        self._build_lock = Lock()   # 同一時間只有一個重掃；被取消的舊重掃很快結束後才開始新的
        self._entries: list[Entry] = []
        self._generation = 0
        self._signature = ""
        self._roots: tuple[Path, ...] = ()
        self._extensions: tuple[str, ...] = ()
        self._excludes: tuple[str, ...] = ()
        self._building = False
        self._loading = False
        self._ready = False
        self._from_cache = False
        self._built_at: float | None = None
        self._errors: tuple[str, ...] = ()
        self._skipped = 0

    # ---- 設定
    def configure(self, roots: tuple[Path, ...], extensions: tuple[str, ...], excludes: tuple[str, ...]) -> bool:
        """設定改變時清空舊索引（舊內容不符合新條件），回傳是否改變。"""
        signature = index_signature(roots, extensions, excludes)
        with self._lock:
            if signature == self._signature:
                return False
            self._signature = signature
            self._roots, self._extensions, self._excludes = tuple(roots), tuple(extensions), tuple(excludes)
            self._reset()
            return True

    def _reset(self) -> None:
        self._generation += 1
        self._entries = []
        self._ready = self._from_cache = False
        self._built_at = None
        self._errors = ()
        self._skipped = 0

    @property
    def extensions(self) -> tuple[str, ...]:
        return self._extensions

    @property
    def excludes(self) -> tuple[str, ...]:
        return self._excludes

    # ---- 讀取
    def entries(self) -> list[Entry]:
        """目前的索引清單；建立中時是持續增加的清單，搜尋只讀取當下長度以內的項目。"""
        with self._lock:
            return self._entries

    def state(self) -> IndexState:
        with self._lock:
            return IndexState(len(self._entries), self._building, self._loading, self._ready, self._from_cache,
                              self._built_at, self._errors, self._skipped)

    # ---- 生命週期
    def load_cache(self, cancel: Event) -> bool:
        with self._lock:
            signature, generation = self._signature, self._generation
            self._loading = True
        try:
            stored = self.store.load(signature, cancel)
        finally:
            with self._lock:
                self._loading = False
        if stored is None:
            return False
        with self._lock:
            if generation != self._generation or self._ready:
                return False
            self._entries = stored.entries
            self._ready = self._from_cache = True
            self._built_at = stored.built_at
        return True

    def rebuild(self, cancel: Event, progress: Callable[[IndexProgress], None] | None = None) -> ScanResult | None:
        """完整重掃。第一次建立時邊掃邊提供搜尋；已有索引時掃完才整份換新。

        取消時回傳不完整結果；設定在掃描期間變更則丟棄並回傳 None。
        """
        with self._build_lock:
            if cancel.is_set():
                return None
            with self._lock:
                self._building = True
                generation, signature = self._generation, self._signature
                roots, extensions, excludes = self._roots, self._extensions, self._excludes
                fresh: list[Entry] = []
                if not self._ready:
                    self._entries = fresh
            try:
                result = scan(roots, extensions, excludes, fresh, cancel, progress)
            finally:
                with self._lock:
                    self._building = False
            with self._lock:
                if generation != self._generation:
                    return None
                if not result.complete:
                    return result
                self._entries = fresh
                self._ready = True
                self._from_cache = False
                self._built_at = time()
                self._errors = result.errors
                self._skipped = result.skipped_links
            self.store.save(signature, fresh)
            return result

    def clear(self) -> None:
        """Ctrl+F5：清除快取與記憶體索引，之後由呼叫者重新建立。"""
        with self._lock:
            self._reset()
        self.store.clear()
