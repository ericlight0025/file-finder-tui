"""畫面文字：狀態列、首頁／資料夾狀態說明與清單每一筆的顯示內容。只產生文字，不碰畫面元件。"""

from __future__ import annotations

from datetime import datetime

import finder
from finder import IndexProgress, Item, ScanReport, display_text
from finder.index import IndexState


def home_status(items, menu: str, favorites, extensions: tuple[str, ...]) -> str:
    invalid = [item.error for item in items if item is not None and item.error]
    warnings = [favorites.error] if favorites and favorites.error else []
    if invalid:
        warnings.append(f"{len(invalid)} 個根目錄／最愛無法讀取；{invalid[0]}")
    if warnings:
        warnings.append("Ctrl+E 查看全部錯誤")
    ready = "尚無最愛；選取檔案或資料夾後按 Ctrl+F 收藏" if menu == "favorites" and not items else "準備搜尋"
    if menu == "favorites" and not items and favorites and favorites.paths and extensions:
        ready = "目前類型篩選沒有符合的最愛"
    return ready + ("\n" + "\n".join(warnings) if warnings else "")


def browse_status(report: ScanReport) -> str:
    text = f"直接子項目 {report.total} 筆" if report.items else "空資料夾"
    if report.errors or report.cancelled:
        text = f"資料夾讀取不完整，已讀取 {report.total} 筆"
    if report.errors:
        text += f"；{len(report.errors)} 項錯誤；Ctrl+E 查看全部錯誤\n{report.errors[0]}"
    if report.skipped_links:
        text += f"；已排除 {report.skipped_links} 個連結／reparse point"
    return text


def index_status(state: IndexState, progress: IndexProgress | None) -> str:
    if state.loading:
        return "正在載入索引快取…"
    if state.building:
        counted = f"；已讀 {progress.directories} 個資料夾、{progress.entries} 筆" if progress else ""
        return ("背景建立索引中，結果會陸續出現" if not state.ready else "背景重掃索引中，完成後自動更新") + counted
    if state.ready:
        source = "（從快取載入）" if state.from_cache else ""
        built = datetime.fromtimestamp(state.built_at).strftime("%H:%M") if state.built_at else "—"
        return f"索引 {state.entries} 筆{source}，{built} 建立"
    return ""


def item_formatter(kind: str, menu: str, favorite_keys: set[str]):
    """回傳把 Item 轉成三行（或瀏覽時兩行）顯示文字的函式。"""

    def format_item(item: Item) -> str:
        star = " ★" if favorite_keys and finder.path_key(item.path) in favorite_keys else ""
        invalid = " [失效／無法讀取]" if item.error else ""
        icon = "📁" if item.is_dir else "📄"
        label = display_text(item.label or item.name)
        # 首頁根目錄顯示完整搜尋路徑；檔案與子項目顯示父目錄以區分同名項目。
        location = item.path if kind == "home" and menu == "folders" else item.path.parent
        prompt = f"{icon} {label}{star}{invalid}\t更新：{item.modified_text}"
        if kind != "browse":
            # 同一資料夾內的路徑只顯示在上方；跨目錄搜尋仍保留路徑以辨識同名檔。
            prompt += f"\n  {display_text(location)}"
        # 留白屬於同一筆選項，方向鍵不會選到額外的空白列。
        prompt += "\n "
        return prompt

    return format_item
