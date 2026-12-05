"""路徑安全：拒絕符號連結與 reparse point、Windows 路徑正規化與錯誤訊息。"""

from __future__ import annotations

import ctypes
import ntpath
import os
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .text import display_text, valid_path_text

REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class ExcludedLinkError(OSError):
    """拒絕目標及父路徑上的符號連結與 Windows reparse point。"""


def own_metadata(path: Path) -> os.stat_result:
    """只 lstat 目標本身並拒絕連結，不逐層檢查父路徑。"""
    metadata = path.lstat()
    if stat.S_ISLNK(metadata.st_mode) or getattr(metadata, "st_file_attributes", 0) & REPARSE_POINT:
        raise ExcludedLinkError(str(path))
    return metadata


def plain_metadata(path: Path) -> os.stat_result:
    # 不用 resolve() 跟隨連結；逐層檢查原始路徑的祖先。
    absolute = Path(os.path.abspath(path))
    for parent in reversed(absolute.parents):
        own_metadata(parent)
    return own_metadata(path)


@contextmanager
def locked_plain_path(path: Path) -> Iterator[os.stat_result]:
    """Windows 開啟交付期間鎖住目標與祖先，禁止刪除或重新命名替換。"""
    if not valid_path_text(str(path)):
        raise ValueError("無效路徑")
    if os.name != "nt":
        yield plain_metadata(path)
        return
    from ctypes import wintypes

    class AttributeTagInfo(ctypes.Structure):
        _fields_ = [("attributes", wintypes.DWORD), ("tag", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    create.restype = wintypes.HANDLE
    info = kernel.GetFileInformationByHandleEx
    info.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    info.restype = wintypes.BOOL
    close = kernel.CloseHandle
    close.argtypes = [wintypes.HANDLE]
    close.restype = wintypes.BOOL
    absolute = Path(os.path.abspath(path))
    handles = []
    try:
        for part in [*reversed(absolute.parents), absolute]:
            # READ_ATTRIBUTES；共享讀寫但不共享 DELETE；以連結本身取得 handle。
            handle = create(str(part), 0x80, 0x1 | 0x2, None, 3, 0x02000000 | 0x00200000, None)
            if handle == ctypes.c_void_p(-1).value:
                raise ctypes.WinError(ctypes.get_last_error())
            handles.append(handle)
            attributes = AttributeTagInfo()
            if not info(handle, 9, ctypes.byref(attributes), ctypes.sizeof(attributes)):
                raise ctypes.WinError(ctypes.get_last_error())
            if attributes.attributes & REPARSE_POINT:
                raise ExcludedLinkError(str(part))
        yield plain_metadata(absolute)
    finally:
        for handle in reversed(handles):
            close(handle)


def path_key(path: str | Path) -> str:
    """以 Windows 規則消除大小寫、分隔符號與相對片段差異。"""
    return ntpath.normcase(ntpath.normpath(os.path.abspath(os.fspath(path))))


def path_error(path: str | Path, error: OSError) -> str:
    if isinstance(error, ExcludedLinkError):
        reason = "不支援符號連結／reparse point"
    elif isinstance(error, PermissionError):
        reason = "沒有讀取權限"
    elif isinstance(error, FileNotFoundError):
        reason = "路徑不存在或網路磁碟未連線"
    elif isinstance(error, NotADirectoryError):
        reason = "不是資料夾"
    else:
        reason = f"無法讀取，請檢查磁碟或網路連線（系統代碼 {error.winerror if hasattr(error, 'winerror') else error.errno}）"
    return f"{display_text(path)}：{reason}"



def is_link(metadata: os.stat_result) -> bool:
    """符號連結與所有 Windows reparse point（含 junction）一律視為連結。"""
    return stat.S_ISLNK(metadata.st_mode) or bool(getattr(metadata, "st_file_attributes", 0) & REPARSE_POINT)


def validate_folder(path: Path) -> str:
    try:
        metadata = plain_metadata(path)
        if not stat.S_ISDIR(metadata.st_mode):
            raise NotADirectoryError(str(path))
        with os.scandir(path):
            pass
    except OSError as error:
        return path_error(path, error)
    except ValueError:
        return f"{display_text(path)}：路徑格式錯誤"
    return ""


