"""掃描磁碟：逐層走訪根目錄，產生平面索引項目；不讀取檔案內容。"""

from __future__ import annotations

import fnmatch
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from time import monotonic
from typing import Callable

from .models import Entry, IndexProgress
from .paths import ExcludedLinkError, is_link, path_error, path_key, plain_metadata
from .text import name_key

PROGRESS_INTERVAL_SECONDS = 0.2
MAX_ERRORS = 10_000


class Excluder:
    """排除規則：含路徑分隔符號的是完整路徑（該資料夾及其下全部），其餘是名稱萬用字元，例如 node_modules、*.tmp。"""

    def __init__(self, patterns: tuple[str, ...]):
        self.paths: list[str] = []
        self.names: list[re.Pattern] = []
        for pattern in patterns:
            pattern = pattern.strip()
            if not pattern:
                continue
            if "/" in pattern or "\\" in pattern:
                self.paths.append(path_key(pattern).rstrip("\\"))
            else:
                self.names.append(re.compile(fnmatch.translate(pattern), re.IGNORECASE))

    def skip(self, name: str, key: str | None = None) -> bool:
        """key 為完整路徑的 path_key；只有資料夾需要比對完整路徑。"""
        if any(rule.match(name) for rule in self.names):
            return True
        return key is not None and any(key == prefix or key.startswith(prefix + "\\") for prefix in self.paths)


@dataclass(frozen=True)
class ScanResult:
    complete: bool
    errors: tuple[str, ...] = ()
    skipped_links: int = 0
    directories: int = 0


def make_entry(name: str, parent: str, parent_key: str, modified: float | None, is_dir: bool) -> Entry:
    return (name_key(name), name, parent, parent_key, modified, is_dir)


def scan(roots: tuple[Path, ...], extensions: tuple[str, ...], excludes: tuple[str, ...], out: list[Entry],
         cancel: Event, progress: Callable[[IndexProgress], None] | None = None) -> ScanResult:
    """把資料夾與符合類型的檔案依序加入 out（只附加，其他執行緒可同時讀取前段）。

    extensions 為空代表收錄所有檔案。符號連結與 Windows reparse point（含 junction）一律跳過，
    避免跨出範圍或形成循環。單一資料夾讀取失敗只記錄錯誤，不中斷整體掃描。
    """
    excluder = Excluder(excludes)
    suffixes = tuple("." + extension for extension in extensions)
    errors: list[str] = []
    skipped = directories = 0
    last = float("-inf")
    seen: set[str] = set()
    stack: list[Path] = []

    def report(current: Path | None, force: bool = False) -> None:
        nonlocal last
        now = monotonic()
        if progress is not None and (force or now - last >= PROGRESS_INTERVAL_SECONDS):
            last = now
            progress(IndexProgress(directories, len(out), len(errors), skipped, current))

    def error(message: str) -> None:
        if len(errors) < MAX_ERRORS:
            errors.append(message)

    keys = {path_key(root).rstrip("\\") for root in roots}
    for root in reversed(roots):
        key = path_key(root).rstrip("\\")
        # 重疊的根目錄只走訪一次：被其他根目錄包含的根目錄由外層負責。
        if key in seen or any(key.startswith(other + "\\") for other in keys) or excluder.skip(root.name, key):
            continue
        seen.add(key)
        try:
            metadata = plain_metadata(root)
            if not stat.S_ISDIR(metadata.st_mode):
                raise NotADirectoryError(str(root))
        except ExcludedLinkError:
            skipped += 1
            continue
        except OSError as failure:
            error(path_error(root, failure))
            continue
        # 根目錄本身也參與名稱比對（磁碟根目錄沒有名稱則略過）。
        if root.name:
            parent = str(root.parent)
            out.append(make_entry(root.name, parent, path_key(parent), metadata.st_mtime, True))
        stack.append(root)

    while stack:
        if cancel.is_set():
            report(None, True)
            return ScanResult(False, tuple(errors), skipped, directories)
        directory = stack.pop()
        directories += 1
        report(directory)
        parent = str(directory)
        parent_key = path_key(directory)
        subdirectories = []
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        name = entry.name
                        is_dir = entry.is_dir(follow_symlinks=False)
                        if not is_dir and suffixes and not name.casefold().endswith(suffixes):
                            continue
                        metadata = entry.stat(follow_symlinks=False)
                        if entry.is_symlink() or is_link(metadata):
                            skipped += 1
                            continue
                        is_dir = stat.S_ISDIR(metadata.st_mode)
                        if is_dir:
                            if excluder.skip(name, path_key(entry.path)):
                                continue
                            subdirectories.append(Path(entry.path))
                        elif excluder.skip(name):
                            continue
                        out.append(make_entry(name, parent, parent_key, metadata.st_mtime, is_dir))
                    except OSError as failure:
                        error(path_error(entry.path, failure))
        except OSError as failure:
            error(path_error(directory, failure))
        stack.extend(reversed(subdirectories))
    report(None, True)
    return ScanResult(not cancel.is_set(), tuple(errors), skipped, directories)
