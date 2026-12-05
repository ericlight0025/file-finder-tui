"""文字與 JSON 安全處理：讓外部文字可安全顯示、統一名稱比對形式。"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

MAX_JSON_BYTES = 2 * 1024 * 1024
BIDI_CONTROLS = {0x061C, 0x200E, 0x200F, *range(0x202A, 0x202F), *range(0x2066, 0x206A)}


def display_text(value: object, *, multiline: bool = False) -> str:
    """讓外部文字中的終端控制碼與方向控制字元可見，不改動實際路徑。"""
    def visible(character: str) -> str:
        code = ord(character)
        if character == "\n" and multiline:
            return character
        if code < 32 or 0x7F <= code <= 0x9F:
            return f"\\x{code:02x}"
        if code in BIDI_CONTROLS or code in {0x2028, 0x2029} or 0xD800 <= code <= 0xDFFF:
            return f"\\u{code:04x}"
        return character
    return "".join(visible(character) for character in str(value))


_INVALID_PATH_CHARACTERS = re.compile("[\x00\ud800-\udfff]")


def valid_path_text(value: object) -> bool:
    """非空白、不含 NUL 與孤立代理字元（無法編碼成 Windows 路徑）。"""
    return isinstance(value, str) and bool(value.strip()) and _INVALID_PATH_CHARACTERS.search(value) is None


def read_json(file: Path) -> object:
    """有界讀取本機 JSON；格式、深度或編碼異常由呼叫者提供錯誤提示。"""
    with file.open("rb") as stream:
        data = stream.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise ValueError("JSON 超過 2 MiB 大小限制")
    try:
        return json.loads(data.decode("utf-8-sig"))
    except RecursionError as error:
        raise ValueError("JSON 巢狀層級過深") from error




@lru_cache(maxsize=1_000_000)
def name_key(text: str) -> str:
    """名稱比對前統一 Unicode 相容形式與大小寫：全形英數與 NFD 組合字元可對應一般輸入。"""
    return unicodedata.normalize("NFKC", text).casefold()
