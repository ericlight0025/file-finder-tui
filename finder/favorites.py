"""我的最愛：收藏清單的讀取、原子保存與名稱篩選。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from threading import Event

from .browse import matches_types, path_item
from .models import ScanReport
from .paths import path_key
from .query import QueryError, SearchOptions, compile_query, entry_of, search_key
from .text import MAX_JSON_BYTES, display_text, read_json, valid_path_text


class Favorites:
    def __init__(self, file: Path):
        self.file = file
        self.paths: list[Path] = []
        self.error = ""
        try:
            data = read_json(file)
            if not isinstance(data, list) or any(not valid_path_text(path) or not Path(path).is_absolute() for path in data):
                raise ValueError("最愛格式錯誤")
            keys = set()
            for value in data:
                if path_key(value) not in keys:
                    self.paths.append(Path(value))
                    keys.add(path_key(value))
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            self.error = f"無法讀取最愛檔案，收藏已停用；請檢查格式、路徑及 2 MiB 大小限制後重啟：{display_text(file)}"

    def contains(self, path: Path) -> bool:
        return any(path_key(saved) == path_key(path) for saved in self.paths)

    def toggle(self, path: Path) -> bool:
        if self.error:
            raise ValueError(self.error)
        if not valid_path_text(str(path)) or not path.is_absolute():
            raise ValueError("收藏必須使用有效的完整絕對路徑。")
        exists = self.contains(path)
        if not exists:
            item = path_item(path)
            if item.error:
                raise ValueError(f"只能收藏可讀取的一般檔案或資料夾。{item.error}")
        updated = [saved for saved in self.paths if path_key(saved) != path_key(path)] if exists else [*self.paths, path]
        serialized = json.dumps([str(saved) for saved in updated], ensure_ascii=False, indent=2) + "\n"
        if len(serialized.encode("utf-8")) > MAX_JSON_BYTES:
            raise ValueError("最愛保存失敗：超過 2 MiB 大小限制，原有收藏保持不變。")
        temporary = None
        try:
            # 暫存檔與目的檔位於同一資料夾，成功寫入後再原子替換。
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.file.parent, prefix=".favorites-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(serialized)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.file)
        except OSError as error:
            raise ValueError("最愛保存失敗，原有收藏保持不變；請檢查專案資料夾的寫入權限。") from error
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
        self.paths = updated
        return not exists


def list_favorites(favorites: Favorites, cancel: Event, *, options: SearchOptions = SearchOptions(),
                   extensions: tuple[str, ...] = ()) -> tuple:
    """只讀取已收藏路徑，不展開其中的資料夾；資料夾排序在前。"""
    items = []
    for path in tuple(favorites.paths):
        if cancel.is_set():
            break
        item = path_item(path)
        if matches_types(item, extensions):
            items.append(item)
    items.sort(key=lambda item: search_key("", item, options.sort))
    return tuple(items)


def search_favorites(favorites: Favorites, query: str, cancel: Event, *, options: SearchOptions = SearchOptions(),
                     extensions: tuple[str, ...] = ()) -> ScanReport:
    """以相同搜尋語法篩選收藏名稱，保留取消與讀取錯誤資訊。"""
    items = list_favorites(favorites, cancel, options=options, extensions=extensions)
    try:
        compiled = compile_query(query)
    except QueryError as error:
        return ScanReport(query_error=str(error))
    matches = sorted((item for item in items if not compiled.empty and compiled.rank(entry_of(item)) is not None),
                     key=lambda item: search_key(query, item, options.sort))
    return ScanReport(tuple(matches), len(matches), len(items), tuple(item.error for item in items if item.error), cancel.is_set())
