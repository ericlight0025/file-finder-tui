"""分頁首頁：資料夾分頁列出設定的根目錄，最愛分頁列出收藏。"""

from __future__ import annotations

from threading import Event

from .browse import path_item
from .config import Config
from .favorites import Favorites, list_favorites
from .query import SearchOptions


def list_home_items(config: Config, favorites: Favorites, cancel: Event, menu: str = "folders", *,
                    options: SearchOptions = SearchOptions(), extensions: tuple[str, ...] = ()) -> tuple:
    """讀取指定分頁的首頁項目，前端不直接存取檔案系統。"""
    if menu == "favorites":
        return list_favorites(favorites, cancel, options=options, extensions=extensions)
    items = []
    for root in config.roots:
        if cancel.is_set():
            break
        items.append(path_item(root.path, root.name, require_dir=True))
    return tuple(items)
