"""資料夾瀏覽：直接讀取單一資料夾的子項目（不經過索引，所以永遠是最新內容）。"""

from __future__ import annotations

import os
import stat
from pathlib import Path
from threading import Event

from .models import Item, ScanReport
from .paths import ExcludedLinkError, is_link, path_error, plain_metadata, validate_folder
from .query import SearchOptions, search_key
from .text import display_text


def dir_entry_item(entry: os.DirEntry) -> Item | None:
    """排除符號連結及所有 Windows reparse point，包含 junction。"""
    metadata = entry.stat(follow_symlinks=False)
    if entry.is_symlink() or is_link(metadata):
        return None
    return Item(Path(entry.path), stat.S_ISDIR(metadata.st_mode), modified_at=metadata.st_mtime)


def path_item(path: Path, label: str = "", require_dir: bool = False) -> Item:
    """取得首頁／收藏項目的類型與時間；失效路徑仍保留供移除。"""
    try:
        metadata = plain_metadata(path)
        is_dir = stat.S_ISDIR(metadata.st_mode)
        if require_dir and not is_dir:
            return Item(path, False, label, f"{display_text(path)}：不是資料夾", metadata.st_mtime)
        if not is_dir and not stat.S_ISREG(metadata.st_mode):
            return Item(path, False, label, f"{display_text(path)}：不是一般檔案或資料夾", metadata.st_mtime)
        error = validate_folder(path) if is_dir else ""
        return Item(path, is_dir, label, error, metadata.st_mtime)
    except OSError as error:
        return Item(path, require_dir, label, path_error(path, error))
    except ValueError:
        return Item(path, require_dir, label, f"{display_text(path)}：路徑格式錯誤")


def matches_types(item: Item, extensions: tuple[str, ...]) -> bool:
    """資料夾一律顯示（才能往下走）；檔案只顯示「類型」框中的副檔名，空白代表全部。"""
    return item.is_dir or not extensions or item.name.casefold().endswith(tuple("." + extension for extension in extensions))


def browse_folder(directory: Path, cancel: Event | None = None, *, options: SearchOptions = SearchOptions(),
                  extensions: tuple[str, ...] = ()) -> ScanReport:
    """只讀取直接子項目，不遞迴、不設筆數上限。"""
    cancel = cancel or Event()
    items, errors = [], []
    scanned = skipped_links = 0
    try:
        # 瀏覽是直接操作；拒絕目標或父路徑被替換成連結。
        metadata = plain_metadata(directory)
        if not stat.S_ISDIR(metadata.st_mode):
            raise NotADirectoryError(str(directory))
        with os.scandir(directory) as entries:
            for entry in entries:
                if cancel.is_set():
                    break
                scanned += 1
                try:
                    item = dir_entry_item(entry)
                except OSError as error:
                    errors.append(path_error(entry.path, error))
                    continue
                if item is None:
                    skipped_links += 1
                elif matches_types(item, extensions):
                    items.append(item)
    except ExcludedLinkError:
        skipped_links += 1
    except OSError as error:
        errors.append(path_error(directory, error))
    except ValueError:
        errors.append(f"{display_text(directory)}：路徑格式錯誤")
    items.sort(key=lambda item: search_key("", item, options.sort))
    return ScanReport(tuple(items), len(items), scanned, tuple(errors), cancel.is_set(), skipped_links=skipped_links)
