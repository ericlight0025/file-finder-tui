"""啟動入口：解析命令列、--check 驗證設定，或開啟 TUI。

畫面在 ui/，檔案處理在 finder/。測試與舊程式以 main.X 取用的名稱在此重新匯出。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import finder
from finder import display_text
from ui.app import DOUBLE_ESCAPE_SECONDS, FileFinderApp, SCOPE_OPTIONS, SORT_OPTIONS
from ui.messages import FavoriteResult, IndexEvent, IOResult
from ui.navigation import Navigation, RequestGate, View
from ui.theme import BLUE_THEME, SAGE_THEME, THEME_OPTIONS, WARM_THEME
from ui.widgets import ConfirmOpen, ErrorDetails, FileList, HistoryPicker, LazyOptions

__all__ = ["BLUE_THEME", "ConfirmOpen", "DOUBLE_ESCAPE_SECONDS", "ErrorDetails", "FavoriteResult", "FileFinderApp", "FileList", "HistoryPicker",
           "IOResult", "IndexEvent", "LazyOptions", "Navigation", "RequestGate", "SAGE_THEME", "SCOPE_OPTIONS", "SORT_OPTIONS",
           "THEME_OPTIONS", "View", "WARM_THEME", "main"]


def main() -> int:
    parser = argparse.ArgumentParser(description="只搜尋名稱、不修改原始檔案的 Windows TUI。")
    parser.add_argument("--config", type=Path, default=Path(__file__).with_name("config.json"), help="設定檔路徑")
    parser.add_argument("--check", action="store_true", help="只驗證設定與搜尋根目錄，不啟動 TUI 或遞迴搜尋")
    args = parser.parse_args()
    if args.check:
        try:
            config = finder.load_config(args.config)
        except ValueError as error:
            print(str(error))
            return 1
        invalid = False
        for root in config.roots:
            error = finder.validate_folder(root.path)
            print(f"{display_text(root.name)}：{error or display_text(root.path) + '（可讀取）'}")
            invalid |= bool(error)
        return int(invalid)
    FileFinderApp(args.config).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
