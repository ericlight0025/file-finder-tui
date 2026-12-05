"""對選取項目的動作：開啟檔案、開啟所在資料夾、複製路徑。所有動作都先做路徑安全檢查。"""

from __future__ import annotations

import ctypes
import os
import stat
import subprocess
from pathlib import Path
from typing import Callable

from .paths import locked_plain_path, path_error, validate_folder
from .text import display_text, valid_path_text


def open_file(path: Path, opener: Callable[[str], None] | None) -> str:
    """要求作業系統開啟單一檔案，回傳前端可顯示的結果訊息。"""
    try:
        with locked_plain_path(path) as metadata:
            if not stat.S_ISREG(metadata.st_mode):
                raise FileNotFoundError(str(path))
            if opener is None:
                return "此工具的檔案開啟功能僅支援 Windows。"
            opener(str(path))
        return f"已要求 Windows 開啟：{display_text(path)}"
    except OSError as error:
        return path_error(path, error)
    except ValueError:
        return f"{display_text(path)}：路徑格式錯誤"


def open_containing_folder(path: Path, opener: Callable[[str], None] | None) -> str:
    """只要求 Windows 開啟父資料夾，不執行選取的檔案。"""
    error = validate_folder(path.parent)
    if error:
        return error
    if opener is None:
        return "此工具的檔案開啟功能僅支援 Windows。"
    try:
        with locked_plain_path(path.parent) as metadata:
            if not stat.S_ISDIR(metadata.st_mode):
                raise NotADirectoryError(str(path.parent))
            opener(str(path.parent))
        return f"已要求 Windows 開啟所在資料夾：{display_text(path.parent)}"
    except OSError as error:
        return path_error(path.parent, error)


def system_clip_exe() -> Path | None:
    """以 Windows API 取得系統目錄中的 clip.exe，不搜尋工作目錄或 PATH。"""
    if os.name != "nt":
        return None
    buffer = ctypes.create_unicode_buffer(32768)
    if not ctypes.windll.kernel32.GetSystemDirectoryW(buffer, len(buffer)):
        return None
    clip = Path(buffer.value) / "clip.exe"
    return clip if clip.is_file() else None


def copy_path(path: Path, runner: Callable[[list[str], bytes], None] | None = None) -> str:
    """把完整路徑放進 Windows 剪貼簿；只傳文字，不執行或開啟選取的項目。"""
    text = str(path)
    if not valid_path_text(text):
        return f"{display_text(path)}：路徑格式錯誤"
    if runner is None:
        clip = system_clip_exe()
        if clip is None:
            return "已送出複製要求（終端機剪貼簿）；若沒有複製成功，請改用 Windows Terminal。"
        runner = lambda command, data: subprocess.run(command, input=data, check=True, timeout=5,
                                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        command = [str(clip)]
    else:
        command = ["clip.exe"]
    try:
        # clip.exe 以 UTF-16 加 BOM 讀取，中文路徑才不會變亂碼。
        runner(command, "\ufeff".encode("utf-16-le") + text.encode("utf-16-le"))
    except (OSError, subprocess.SubprocessError):
        return "複製路徑失敗，請稍後再試。"
    return f"已複製路徑：{display_text(path)}"
