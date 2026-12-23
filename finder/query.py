"""搜尋語法：解析查詢文字、比對名稱、計算相關性與排序鍵。

    契變 2026      名稱同時包含兩個關鍵字（不分大小寫、全形半形）
    "契變 報告"    完整片語（含空白）
    !備份          排除名稱含「備份」的項目
    *.sql  a?c     萬用字元，比對整個名稱
    ext:sql;md     副檔名為其中之一的檔案
    regex:^IMG_\\d+ 正規表示式比對名稱
    src\\main       含 \\ 或 / 的關鍵字比對完整路徑
"""

from __future__ import annotations

import fnmatch
import re
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from .models import Entry, IS_DIR, Item, MTIME, NAME, NAME_KEY, PARENT_KEY
from .paths import path_key
from .text import name_key

TOKEN_PATTERN = re.compile(r'!?"[^"]*"?|\S+')
# 只有「重複的括號」（例如 (a+)+、(a|aa)*）會讓比對時間隨檔名長度倍增，其他寫法不必檢查。
REPEATED_GROUP = re.compile(r"\)(?:[*+]|\{[\d,])")
SORTS = ("relevance", "name", "modified")


class QueryError(ValueError):
    """查詢語法錯誤，例如無效的正規表示式。"""


@dataclass(frozen=True)
class SearchOptions:
    """搜尋與瀏覽共用的排序條件；不影響索引內容。"""
    sort: str = "relevance"

    def __post_init__(self):
        if self.sort not in SORTS:
            raise ValueError("不支援的排序方式")


Predicate = Callable[[Entry], bool]


def _never_finishes(pattern: re.Pattern[str]) -> bool:
    """正規表示式遇到長檔名是否會停不下來；比對到一半無法取消，所以要在搜尋前擋下。

    拿一串重複的字試跑：正常寫法不到 1 毫秒；會爆量的寫法每多一個字時間就加倍，30 個字左右就超過門檻。
    用執行緒的 CPU 時間計算，電腦忙碌時不會誤判。
    """
    source = pattern.pattern.lower()
    if not REPEATED_GROUP.search(source):
        return False
    chars = dict.fromkeys("a0_ " + source)
    units = [*chars, *re.findall(r"[^\W_]{2,}", source)]
    tails = ["\0", "a", "0", *(char for char in chars if not char.isalnum())]
    for unit in units:
        for tail in tails:
            for count in range(1, 41):
                started = time.thread_time()
                pattern.search(unit * count + tail)
                if time.thread_time() - started > 0.05:
                    return True
    return False


def _full_path_key(entry: Entry) -> str:
    return entry[PARENT_KEY].rstrip("\\") + "\\" + entry[NAME_KEY]


def _term_predicate(raw: str) -> tuple[Predicate, str | None]:
    """回傳 (判斷函式, 可用於相關性的純文字關鍵字或 None)。"""
    if raw.startswith('"'):
        text = name_key(raw.strip('"'))
        if not text:
            return (lambda entry: True), None
        if "\\" in text or "/" in text:
            text = text.replace("/", "\\")
            return (lambda entry: text in _full_path_key(entry)), None
        return (lambda entry: text in entry[NAME_KEY]), text
    lowered = raw.casefold()
    if lowered.startswith("ext:"):
        suffixes = tuple("." + name_key(part.strip().lstrip("*").lstrip(".")) for part in raw[4:].split(";") if part.strip(" .*"))
        if not suffixes:
            return (lambda entry: True), None
        return (lambda entry: not entry[IS_DIR] and entry[NAME_KEY].endswith(suffixes)), None
    if lowered.startswith("regex:"):
        try:
            pattern = re.compile(raw[6:], re.IGNORECASE)
        except re.error as error:
            raise QueryError(f"正規表示式錯誤：{error}") from error
        if _never_finishes(pattern):
            raise QueryError("這個正規表示式遇到長檔名會停不下來：重複的括號裡又有重複。請少一層，例如 (a+)+ 改成 a+")
        return (lambda entry: pattern.search(entry[NAME]) is not None), None
    text = name_key(raw)
    if "*" in text or "?" in text:
        pattern = re.compile(fnmatch.translate(text.replace("/", "\\")), re.IGNORECASE | re.DOTALL)
        if "\\" in text or "/" in text:
            return (lambda entry: pattern.match(_full_path_key(entry)) is not None), None
        return (lambda entry: pattern.match(entry[NAME_KEY]) is not None), None
    if "\\" in text or "/" in text:
        text = text.replace("/", "\\")
        return (lambda entry: text in _full_path_key(entry)), None
    return (lambda entry: text in entry[NAME_KEY]), text


@dataclass(frozen=True)
class Query:
    text: str
    predicates: tuple[Predicate, ...]
    phrase: str
    simple_words: tuple[str, ...] | None  # 只有一般關鍵字時用最快的路徑

    @property
    def empty(self) -> bool:
        return not self.predicates

    def rank(self, entry: Entry) -> int | None:
        """不符合回傳 None；整段連續命中為 0，其餘為 1。"""
        name = entry[NAME_KEY]
        if self.simple_words is not None:
            if not all(word in name for word in self.simple_words):
                return None
        elif not all(predicate(entry) for predicate in self.predicates):
            return None
        return 0 if not self.phrase or self.phrase in name else 1


@lru_cache(maxsize=64)
def compile_query(text: str) -> Query:
    predicates: list[Predicate] = []
    words: list[str] = []
    simple = True
    for token in TOKEN_PATTERN.findall(text):
        negated = token.startswith("!") and len(token) > 1
        raw = token[1:] if negated else token
        predicate, word = _term_predicate(raw)
        if negated:
            predicates.append((lambda inner: lambda entry: not inner(entry))(predicate))
            simple = False
        else:
            predicates.append(predicate)
            if word is None:
                simple = False
            else:
                words.append(word)
    # 相關性沿用舊版規則：查詢整段（去頭尾空白）連續出現在名稱中優先。
    phrase = name_key(text).strip() if simple else " ".join(words)
    return Query(text, tuple(predicates), phrase, tuple(words) if simple else None)


def entry_of(item: Item) -> Entry:
    """把單一 Item（收藏、瀏覽）轉成索引項目格式，以共用同一套比對。"""
    parent = str(item.path.parent)
    return (name_key(item.name), item.name, parent, path_key(parent), item.modified_at, item.is_dir)


def match_rank(query: str, name: str) -> int | None:
    """相容舊介面：只比對名稱。"""
    compiled = compile_query(query)
    if compiled.empty:
        return None
    return compiled.rank((name_key(name), name, "", "", None, False))


def entry_sort_key(query: Query | None, sort: str) -> Callable[[Entry], tuple]:
    """資料夾永遠在前；未知修改時間排在同類項目的最後。"""
    if sort == "modified":
        return lambda entry: (not entry[IS_DIR], entry[MTIME] is None, -(entry[MTIME] or 0), entry[NAME_KEY], entry[PARENT_KEY])
    if sort == "name" or query is None or query.empty:
        return lambda entry: (not entry[IS_DIR], entry[NAME_KEY], entry[PARENT_KEY])
    # 排序只用在已符合的項目：相關性只需看整段是否連續出現，不必重新比對全部條件。
    phrase = query.phrase
    return lambda entry: (not entry[IS_DIR], 0 if not phrase or phrase in entry[NAME_KEY] else 1,
                          len(entry[NAME]), entry[NAME_KEY], entry[PARENT_KEY])


def search_key(query: str, item: Item, sort: str = "relevance") -> tuple:
    """Item 版本的排序鍵（收藏與資料夾瀏覽使用）。"""
    compiled = compile_query(query) if query.strip() else None
    return entry_sort_key(compiled, sort)(entry_of(item))
