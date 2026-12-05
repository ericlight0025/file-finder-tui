"""前後端共用的資料型別：清單項目、搜尋報告與進度。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Sequence


@dataclass(frozen=True)
class Item:
    path: Path
    is_dir: bool
    label: str = ""
    error: str = ""
    modified_at: float | None = None

    @property
    def name(self) -> str:
        return self.path.name or str(self.path)

    @property
    def modified_text(self) -> str:
        """依執行電腦的本地時區顯示檔案系統修改時間。"""
        if self.modified_at is None:
            return "無法取得"
        try:
            return datetime.fromtimestamp(self.modified_at).strftime("%Y-%m-%d %H:%M:%S")
        except (OSError, OverflowError, ValueError):
            return "無法取得"


@dataclass(frozen=True)
class ScanReport:
    """搜尋或瀏覽的結果；items 可以是延遲建立 Item 的序列。"""
    items: Sequence[Item] = ()
    total: int = 0
    scanned: int = 0
    errors: tuple[str, ...] = ()
    cancelled: bool = False
    indexing: bool = False
    skipped_links: int = 0
    index_errors: tuple[str, ...] = ()  # 建立索引時無法讀取的資料夾；不影響本次結果是否完整
    query_error: str = ""               # 搜尋語法錯誤，例如無效的正規表示式

    @property
    def complete(self) -> bool:
        return not (self.cancelled or self.indexing or self.errors)

    def status(self) -> str:
        if self.query_error:
            return f"搜尋語法錯誤：{self.query_error}"
        if self.complete:
            result = f"命中總數 {self.total} 筆"
        else:
            reasons = []
            if self.cancelled:
                reasons.append("已取消")
            if self.indexing:
                reasons.append("索引建立中")
            if self.errors:
                reasons.append(f"{len(self.errors)} 項讀取錯誤")
            result = f"結果不完整（{'、'.join(reasons)}）；目前找到 {self.total} 筆"
        result += f"；比對 {self.scanned} 個索引項目"
        if self.skipped_links:
            result += f"；已排除 {self.skipped_links} 個連結／reparse point"
        if self.errors:
            result += f"；Ctrl+E 查看全部錯誤\n{self.errors[0]}"
        elif self.index_errors:
            result += f"；建立索引時有 {len(self.index_errors)} 個項目無法讀取，Ctrl+E 查看"
        return result


@dataclass(frozen=True)
class IndexProgress:
    """背景建立索引的進度；由掃描器回報、介面顯示。"""
    directories: int = 0
    entries: int = 0
    errors: int = 0
    skipped_links: int = 0
    directory: Path | None = None


# 平面索引的每一筆是一個 tuple（比 dataclass 省記憶體，百萬筆仍可承受）：
#   0 名稱比對鍵（NFKC + casefold）  1 名稱  2 父資料夾路徑
#   3 父資料夾比對鍵（path_key）      4 修改時間  5 是否為資料夾
NAME_KEY, NAME, PARENT, PARENT_KEY, MTIME, IS_DIR = range(6)
Entry = tuple
