"""索引快取：把平面索引存進本機 SQLite，下次啟動直接載入。

只保存路徑、名稱、類型與修改時間；不使用 pickle（被竄改的 pickle 檔載入時可執行程式）。
資料以 JSON 文字分段保存，讀回時逐筆檢查型別與路徑，不信任檔案內容。
"""

from __future__ import annotations

import json
import re
import sqlite3
import stat
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Lock
from time import time
from unicodedata import normalize

from .models import Entry, IS_DIR, MTIME, NAME, PARENT
from .paths import path_key, plain_metadata
from .text import valid_path_text

STORE_VERSION = 1
CHUNK_DIRECTORIES = 2_000
MAX_CHUNK_BYTES = 64 * 1024 * 1024
MAX_ENTRIES = 5_000_000
# 名稱不可含 NUL、路徑分隔符號或孤立代理字元。
_BAD_NAME = re.compile("[\\x00/\\\\\\ud800-\\udfff]")


@dataclass(frozen=True)
class StoredIndex:
    entries: list[Entry]
    built_at: float
    signature: str


def index_signature(roots: tuple[Path, ...], extensions: tuple[str, ...], excludes: tuple[str, ...]) -> str:
    """快取只在根目錄、類型與排除規則都相同時才能沿用。"""
    return json.dumps([sorted(path_key(root) for root in roots), list(extensions), list(excludes)], ensure_ascii=True)


class IndexStore:
    def __init__(self, file: Path | None):
        self.file = file
        self.error = ""
        self.warning = ""
        self._lock = Lock()

    def _connect(self) -> sqlite3.Connection:
        try:
            metadata = plain_metadata(self.file)
            if not stat.S_ISREG(metadata.st_mode):
                raise ValueError("索引路徑不是一般檔案")
        except FileNotFoundError:
            pass
        connection = sqlite3.connect(self.file, timeout=2)
        try:
            # 不覆寫不屬於本程式、版本不符或損壞的資料庫。
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if tables and not {"flat_meta", "flat_chunks"}.issubset(tables):
                raise ValueError("索引資料庫格式不符")
            connection.execute("CREATE TABLE IF NOT EXISTS flat_meta (version INTEGER NOT NULL, signature TEXT NOT NULL, built_at REAL NOT NULL)")
            connection.execute("CREATE TABLE IF NOT EXISTS flat_chunks (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
            if any(row[0] != STORE_VERSION for row in connection.execute("SELECT version FROM flat_meta")):
                raise ValueError("索引版本不符")
            connection.commit()
            return connection
        except Exception:
            connection.close()
            raise

    @staticmethod
    def _transient(error: Exception) -> bool:
        code = getattr(error, "sqlite_errorcode", None)
        return isinstance(error, sqlite3.OperationalError) and type(code) is int and (code & 0xFF) in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}

    def _failed(self, error: Exception) -> None:
        if self._transient(error):
            self.warning = "索引快取暫時被鎖定（可能有另一個實例），本次不讀寫快取；搜尋仍可使用。"
        else:
            self.error = "索引快取無法讀寫，已改用記憶體索引；搜尋仍可使用。"

    def load(self, signature: str, cancel: Event) -> StoredIndex | None:
        """簽章不符、格式錯誤或取消時回傳 None；異常檔案保留不刪。"""
        if self.file is None or self.error:
            return None
        try:
            with self._lock:
                connection = self._connect()
                try:
                    meta = connection.execute("SELECT version, signature, built_at FROM flat_meta").fetchall()
                    if len(meta) != 1 or meta[0][0] != STORE_VERSION or meta[0][1] != signature or type(meta[0][2]) is not float:
                        return None
                    entries: list[Entry] = []
                    # 先只讀長度：任何一段過大或型別不對就整份拒用，不使用缺了一段的索引。
                    sizes = connection.execute("SELECT id, typeof(payload), length(CAST(payload AS BLOB)) FROM flat_chunks ORDER BY id").fetchall()
                    if any(kind != "text" or size > MAX_CHUNK_BYTES for _, kind, size in sizes):
                        return None
                    for chunk_id, _, _ in sizes:
                        if cancel.is_set():
                            return None
                        (payload,) = connection.execute("SELECT payload FROM flat_chunks WHERE id = ?", (chunk_id,)).fetchone()
                        if not self._restore_chunk(payload, entries):
                            return None
                    return StoredIndex(entries, meta[0][2], signature)
                finally:
                    connection.close()
        except (OSError, sqlite3.Error, ValueError) as error:
            self._failed(error)
            return None

    @staticmethod
    def _restore_chunk(payload: str, entries: list[Entry]) -> bool:
        """逐筆檢查型別與名稱；任何一筆不合法就整份拒用。這段是百萬筆載入的熱點，所以寫成單一迴圈。"""
        try:
            directories = json.loads(payload)
            if not isinstance(directories, list):
                return False
            append = entries.append
            bad = _BAD_NAME.search
            for directory in directories:
                parent, records = directory
                if not valid_path_text(parent) or not Path(parent).is_absolute() or not isinstance(records, list):
                    return False
                if len(entries) + len(records) > MAX_ENTRIES:
                    return False
                parent_key = path_key(parent)
                for name, is_dir, modified in records:
                    if (type(name) is not str or not name.strip() or bad(name) is not None or name in (".", "..")
                            or type(is_dir) is not bool):
                        return False
                    if modified is not None:
                        if type(modified) not in (int, float) or not -1e15 < modified < 1e15:
                            return False
                        modified = float(modified)
                    append((normalize("NFKC", name).casefold(), name, parent, parent_key, modified, is_dir))
            return True
        except (ValueError, TypeError, RecursionError):
            return False

    def save(self, signature: str, entries: list[Entry]) -> None:
        """在背景執行；一次交易整份替換，失敗時保留舊快取。"""
        if self.file is None or self.error:
            return
        grouped: dict[str, list] = {}
        for entry in entries:
            grouped.setdefault(entry[PARENT], []).append([entry[NAME], entry[IS_DIR], entry[MTIME]])
        directories = list(grouped.items())
        try:
            with self._lock:
                connection = self._connect()
                try:
                    with connection:
                        connection.execute("DELETE FROM flat_meta")
                        connection.execute("DELETE FROM flat_chunks")
                        for start in range(0, len(directories), CHUNK_DIRECTORIES):
                            payload = json.dumps(directories[start:start + CHUNK_DIRECTORIES], ensure_ascii=True, separators=(",", ":"))
                            if len(payload) > MAX_CHUNK_BYTES:
                                raise ValueError("索引分段過大")
                            connection.execute("INSERT INTO flat_chunks (payload) VALUES (?)", (payload,))
                        connection.execute("INSERT INTO flat_meta VALUES (?, ?, ?)", (STORE_VERSION, signature, time()))
                finally:
                    connection.close()
            self.warning = ""
        except (OSError, sqlite3.Error, ValueError) as error:
            self._failed(error)

    def clear(self) -> None:
        """Ctrl+F5：只清除本程式的快取紀錄，不刪除任何搜尋檔案。"""
        if self.file is None or self.error:
            return
        try:
            with self._lock:
                connection = self._connect()
                try:
                    with connection:
                        connection.execute("DELETE FROM flat_meta")
                        connection.execute("DELETE FROM flat_chunks")
                finally:
                    connection.close()
        except (OSError, sqlite3.Error, ValueError) as error:
            self._failed(error)
