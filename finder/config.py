"""設定：讀取 config.json，以及保存使用者在畫面上修改的類型與搜尋歷史（preferences.json）。"""

from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from .history import normalize_history
from .text import MAX_JSON_BYTES, display_text, read_json, valid_path_text

DEFAULT_EXTENSIONS = ("java", "sql", "txt", "md")
DEFAULT_EXCLUDES = ("$Recycle.Bin", "System Volume Information", "node_modules", ".git", "__pycache__")
DEFAULT_REFRESH_MINUTES = 10
MAX_LIST_ITEMS = 1000


@dataclass(frozen=True)
class Root:
    name: str
    path: Path


@dataclass(frozen=True)
class Config:
    roots: tuple[Root, ...]
    # 程式內建立的 Config 預設收錄全部檔案；config.json 沒寫 extensions 時才用 DEFAULT_EXTENSIONS。
    extensions: tuple[str, ...] = ()
    excludes: tuple[str, ...] = DEFAULT_EXCLUDES
    refresh_minutes: int = DEFAULT_REFRESH_MINUTES


def normalize_extensions(text: str | list | tuple) -> tuple[str, ...]:
    """「*.Java, .sql md」→ ("java", "sql", "md")；去重並保留順序。空白代表不篩選。"""
    parts = re.split(r"[;,\s]+", text) if isinstance(text, str) else [str(value) for value in text]
    result: list[str] = []
    for part in parts:
        value = part.strip().lstrip("*").lstrip(".").casefold()
        if value and value not in result and re.fullmatch(r"[^\\/:*?\"<>|\x00-\x1f]{1,32}", value):
            result.append(value)
    return tuple(result)


def _string_list(data: dict, key: str, default: tuple[str, ...]) -> tuple[str, ...]:
    value = data.get(key, list(default))
    if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS or any(not valid_path_text(item) for item in value):
        raise ValueError(f"config.json 的 {key} 必須是文字清單（最多 {MAX_LIST_ITEMS} 項）。")
    return tuple(item.strip() for item in value)


def load_config(path: Path) -> Config:
    try:
        data = read_json(path)
    except FileNotFoundError as error:
        raise ValueError(f"無法讀取 config.json，設定檔尚未建立：{display_text(path)}\n請參考 config.example.json 建立設定檔，填入搜尋資料夾後重啟。") from error
    except (OSError, ValueError) as error:
        raise ValueError(f"無法讀取 config.json，請檢查檔案、JSON 格式及 2 MiB 大小限制：{display_text(path)}") from error
    roots = data.get("roots") if isinstance(data, dict) else None
    if not isinstance(roots, list) or not roots:
        raise ValueError("config.json 的 roots 必須至少包含一個搜尋根目錄。")
    parsed = []
    for index, root in enumerate(roots, 1):
        if not isinstance(root, dict) or not valid_path_text(root.get("path")):
            raise ValueError(f"第 {index} 個根目錄必須設定有效、非空白的 path。")
        try:
            directory = Path(root["path"]).expanduser()
        except (ValueError, RuntimeError) as error:
            raise ValueError(f"第 {index} 個根目錄無法解析，請使用完整絕對路徑。") from error
        if not directory.is_absolute():
            raise ValueError(f"第 {index} 個根目錄請使用完整絕對路徑。")
        name = root.get("name", f"根目錄 {index}")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"第 {index} 個根目錄名稱不可空白。")
        parsed.append(Root(name, directory))
    extensions = normalize_extensions(_string_list(data, "extensions", DEFAULT_EXTENSIONS))
    excludes = _string_list(data, "excludes", DEFAULT_EXCLUDES)
    minutes = data.get("refresh_minutes", DEFAULT_REFRESH_MINUTES)
    if type(minutes) is not int or not 0 <= minutes <= 1440:
        raise ValueError("refresh_minutes 必須是 0～1440 的整數（0 代表不定期重掃）。")
    # 舊版的 max_scan_entries 已不使用；保留在檔案中也不會出錯。
    return Config(tuple(parsed), extensions, excludes, minutes)


class Preferences:
    """畫面上「類型」框的內容與搜尋歷史；與 config.json 分開保存，避免改寫使用者手寫的設定檔。"""

    def __init__(self, file: Path):
        self.file = file
        self.extensions: tuple[str, ...] | None = None
        self.history: tuple[str, ...] = ()
        self.error = ""
        self._lock = Lock()
        try:
            data = read_json(file)
            if not isinstance(data, dict):
                raise ValueError("偏好設定格式錯誤")
            # 歷史格式錯誤只略過歷史，不影響類型。
            self.history = normalize_history(data.get("history"))
            value = data.get("extensions")
            if value is not None:
                if not isinstance(value, list) or len(value) > MAX_LIST_ITEMS or any(not isinstance(item, str) for item in value):
                    raise ValueError("類型格式錯誤")
                self.extensions = normalize_extensions(value)
        except FileNotFoundError:
            pass
        except (OSError, ValueError):
            self.error = f"無法讀取 {display_text(file.name)}，改用 config.json 的類型。"

    def save_extensions(self, extensions: tuple[str, ...]) -> None:
        with self._lock:
            self._write(extensions, self.history, "類型")
            self.extensions = extensions
            self.error = ""

    def save_history(self, history: tuple[str, ...]) -> None:
        history = normalize_history(history)
        with self._lock:
            self._write(self.extensions, history, "搜尋歷史")
            self.history = history

    def _write(self, extensions: tuple[str, ...] | None, history: tuple[str, ...], label: str) -> None:
        """同目錄暫存檔、fsync 後原子替換；失敗時保留舊檔。"""
        data: dict[str, list[str]] = {}
        if extensions is not None:
            data["extensions"] = list(extensions)
        if history:
            data["history"] = list(history)
        serialized = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if len(serialized.encode("utf-8")) > MAX_JSON_BYTES:
            raise ValueError(f"{label}保存失敗：超過 2 MiB 大小限制。")
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.file.parent, prefix=".preferences-", suffix=".tmp", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(serialized)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.file)
        except OSError as error:
            raise ValueError(f"{label}保存失敗，請檢查專案資料夾的寫入權限；本次執行仍會套用。") from error
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
