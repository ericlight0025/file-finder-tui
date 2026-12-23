"""搜尋：在平面索引中套用查詢、範圍與排序，產生結果。"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from threading import Event

from .config import Config
from .index import FlatIndex
from .models import Entry, IS_DIR, Item, MTIME, NAME, NAME_KEY, PARENT, PARENT_KEY, ScanReport
from .paths import path_key
from .query import Query, QueryError, SearchOptions, compile_query, entry_sort_key
from .scanner import scan

CANCEL_CHECK_EVERY = 50_000
SLOW_CANCEL_CHECK_EVERY = 2_000  # 正規表示式等逐筆呼叫的條件較慢，取消要檢查得更勤


def entry_item(entry: Entry) -> Item:
    return Item(Path(entry[PARENT]) / entry[NAME], entry[IS_DIR], modified_at=entry[MTIME])


class EntryItems(Sequence):
    """結果清單只在畫面實際存取時才建立 Item，百萬筆結果也不會一次產生百萬個物件。"""

    def __init__(self, entries: list[Entry]):
        self.entries = entries

    def __len__(self) -> int:
        return len(self.entries)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [entry_item(entry) for entry in self.entries[index]]
        return entry_item(self.entries[index])

    def __eq__(self, other) -> bool:
        return isinstance(other, EntryItems) and other.entries == self.entries

    def find(self, path: Path) -> int | None:
        """依完整路徑找回位置（重查後還原選取）。"""
        key = path_key(path)
        parent, name = key.rsplit("\\", 1) if "\\" in key else ("", key)
        for position, entry in enumerate(self.entries):
            if entry[PARENT_KEY].rstrip("\\") == parent.rstrip("\\") and entry[NAME].lower() == name:
                return position
        return None


def _in_scope(directory: Path | None, recursive: bool):
    if directory is None:
        return None
    key = path_key(directory).rstrip("\\")
    prefix = key + "\\"
    if recursive:
        return lambda entry: entry[PARENT_KEY] == key or entry[PARENT_KEY].startswith(prefix) or entry[PARENT_KEY] == prefix
    return lambda entry: entry[PARENT_KEY].rstrip("\\") == key


def _covered(index: FlatIndex, directory: Path, roots: tuple[Path, ...]) -> bool:
    key = path_key(directory).rstrip("\\")
    return any(key == root or key.startswith(root + "\\") for root in (path_key(root).rstrip("\\") for root in roots))


def filter_entries(entries: list[Entry], query: Query, cancel: Event, scope=None) -> list[Entry] | None:
    """回傳符合的項目；取消時回傳 None。分段處理以便及時回應取消。"""
    matched: list[Entry] = []
    count = len(entries)
    rank = query.rank
    words = query.simple_words
    step = CANCEL_CHECK_EVERY if words is not None else min(CANCEL_CHECK_EVERY, SLOW_CANCEL_CHECK_EVERY)
    for start in range(0, count, step):
        if cancel.is_set():
            return None
        chunk = entries[start:min(count, start + step)]
        if scope is not None:
            chunk = [entry for entry in chunk if scope(entry)]
        # 一般關鍵字（最常見）走最快的路徑：直接比對名稱字串，不經過函式呼叫。
        if words is not None and len(words) == 1:
            word = words[0]
            matched.extend([entry for entry in chunk if word in entry[NAME_KEY]])
        elif words is not None:
            matched.extend([entry for entry in chunk if all(word in entry[NAME_KEY] for word in words)])
        else:
            matched.extend([entry for entry in chunk if rank(entry) is not None])
    return matched


def search_index(index: FlatIndex, query: str, cancel: Event | None = None, *, options: SearchOptions = SearchOptions(),
                 directory: Path | None = None, recursive: bool = True, roots: tuple[Path, ...] = ()) -> ScanReport:
    cancel = cancel or Event()
    if not query.strip():
        return ScanReport()
    try:
        compiled = compile_query(query)
    except QueryError as error:
        return ScanReport(query_error=str(error))
    state = index.state()
    if directory is not None and roots and not _covered(index, directory, roots):
        # 範圍不在索引內（例如收藏的外部資料夾）：只掃描這個資料夾，不加入索引。
        live: list[Entry] = []
        result = scan((directory,), index.extensions, index.excludes, live, cancel)
        live = [entry for entry in live if path_key(entry[PARENT]).rstrip("\\") != path_key(directory.parent).rstrip("\\")]
        if not recursive:
            live = [entry for entry in live if entry[PARENT_KEY].rstrip("\\") == path_key(directory).rstrip("\\")]
        matched = filter_entries(live, compiled, cancel)
        errors, scanned, indexing = result.errors, len(live), False
    else:
        entries = index.entries()
        snapshot = entries[:len(entries)]
        matched = filter_entries(snapshot, compiled, cancel, _in_scope(directory, recursive))
        errors, scanned, indexing = (), len(snapshot), (state.building or state.loading) and not state.ready
    if matched is None:
        return ScanReport(cancelled=True, scanned=scanned)
    matched.sort(key=entry_sort_key(compiled, options.sort))
    return ScanReport(EntryItems(matched), len(matched), scanned, tuple(errors), cancel.is_set(), indexing,
                      state.skipped_links, state.errors)


def build_index(config: Config, cancel: Event | None = None) -> FlatIndex:
    """不使用快取、同步建立索引（命令列檢查與測試使用）。"""
    index = FlatIndex()
    index.configure(tuple(root.path for root in config.roots), config.extensions, config.excludes)
    index.rebuild(cancel or Event())
    return index


def scan_names(config: Config, query: str, cancel: Event | None = None, index: FlatIndex | None = None, *,
               options: SearchOptions = SearchOptions(), directory: Path | None = None, recursive: bool = True) -> ScanReport:
    """在索引中搜尋；沒有提供索引時先同步建立一份。"""
    index = index if index is not None else build_index(config, cancel)
    return search_index(index, query, cancel, options=options, directory=directory, recursive=recursive,
                        roots=tuple(root.path for root in config.roots))
