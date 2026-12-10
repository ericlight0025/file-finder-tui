"""搜尋歷史：最近 10 筆查詢，最新的在最前面，重複的只留一筆。

只處理清單規則，不讀寫檔案（保存由 config.Preferences 負責），也不依賴介面。
"""

from __future__ import annotations

import re

from .text import name_key

MAX_HISTORY = 10
MAX_QUERY_LENGTH = 500
_CONTROL = re.compile("[\x00-\x1f\x7f\ud800-\udfff]")


def clean_query(query: object) -> str:
    """把連續空白合成一個；空白、過長或含控制字元的查詢回傳空字串（不記錄）。"""
    if not isinstance(query, str):
        return ""
    text = " ".join(query.split())
    if not text or len(text) > MAX_QUERY_LENGTH or _CONTROL.search(text):
        return ""
    return text


def history_key(query: str) -> str:
    """判斷是否重複：大小寫、全形半形不同視為同一筆。"""
    return name_key(query)


def normalize_history(values: object) -> tuple[str, ...]:
    """還原保存的歷史：略過無效項目、去重並保留前 10 筆；格式錯誤時回傳空清單。"""
    if not isinstance(values, (list, tuple)):
        return ()
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        query = clean_query(value)
        key = history_key(query)
        if query and key not in seen:
            seen.add(key)
            result.append(query)
            if len(result) == MAX_HISTORY:
                break
    return tuple(result)


def add_query(history: tuple[str, ...], query: str) -> tuple[str, ...]:
    """把查詢放到最前面；已有相同查詢時移到最前面，超過 10 筆時捨棄最舊的。"""
    text = clean_query(query)
    if not text:
        return history
    key = history_key(text)
    return (text, *(item for item in history if history_key(item) != key))[:MAX_HISTORY]


def remove_query(history: tuple[str, ...], query: str) -> tuple[str, ...]:
    key = history_key(query)
    return tuple(item for item in history if history_key(item) != key)
