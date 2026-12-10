"""File Finder 後端：只依賴 Python 標準函式庫，不依賴 TUI。

模組分工（每個模組只負責一件事）：
    text         外部文字的安全顯示、JSON 讀取、名稱比對形式
    paths        路徑安全（拒絕連結／reparse point）、正規化與錯誤訊息
    models       共用資料型別
    config       config.json 與畫面上修改的類型
    scanner      掃描磁碟產生索引項目
    index_store  索引的 SQLite 快取
    index        記憶體平面索引的生命週期
    query        搜尋語法、比對與排序鍵
    search       在索引中套用查詢、範圍與排序
    browse       直接讀取單一資料夾
    favorites    我的最愛
    home         分頁首頁項目
    history      搜尋歷史（最近 10 筆）
    actions      開檔、開所在資料夾、複製路徑
"""

from .actions import copy_path, open_containing_folder, open_file
from .browse import browse_folder, dir_entry_item, path_item
from .config import Config, Preferences, Root, load_config, normalize_extensions
from .favorites import Favorites, list_favorites, search_favorites
from .history import MAX_HISTORY, add_query, normalize_history, remove_query
from .home import list_home_items
from .index import FlatIndex, IndexState
from .index_store import IndexStore
from .models import IndexProgress, Item, ScanReport
from .paths import path_key, validate_folder
from .query import QueryError, SearchOptions, compile_query, match_rank, search_key
from .search import EntryItems, build_index, scan_names, search_index
from .text import display_text

__all__ = [
    "copy_path",
    "open_containing_folder",
    "open_file",
    "browse_folder",
    "dir_entry_item",
    "path_item",
    "Config",
    "Preferences",
    "Root",
    "load_config",
    "normalize_extensions",
    "Favorites",
    "list_favorites",
    "search_favorites",
    "MAX_HISTORY",
    "add_query",
    "normalize_history",
    "remove_query",
    "list_home_items",
    "FlatIndex",
    "IndexState",
    "IndexStore",
    "IndexProgress",
    "Item",
    "ScanReport",
    "path_key",
    "validate_folder",
    "QueryError",
    "SearchOptions",
    "compile_query",
    "match_rank",
    "search_key",
    "EntryItems",
    "build_index",
    "scan_names",
    "search_index",
    "display_text",
]
