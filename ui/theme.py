"""配色：三套低飽和深色主題，色彩集中設定。"""

from __future__ import annotations

from dataclasses import replace

from textual.theme import Theme

# 黑灰為主，僅在焦點與選取列使用低飽和霧藍。
BLUE_THEME = Theme(
    name="file-finder-blue",
    primary="#809fbe",
    secondary="#92979e",
    accent="#809fbe",
    foreground="#d0d2d5",
    background="#0b1016",
    surface="#101820",
    panel="#182330",
    warning="#c5b48e",
    error="#d49a9a",
    success="#91b4a3",
    dark=True,
    variables={
        "text-muted": "#92979e",
        "border-blurred": "#2c3d50",
        "border": "#809fbe",
        "block-cursor-background": "#284563",
        "block-cursor-foreground": "#e0e2e5",
        "block-cursor-text-style": "none",
        "block-cursor-blurred-background": "#23262c",
        "block-cursor-blurred-foreground": "#b5bac2",
        "block-cursor-blurred-text-style": "none",
        "block-hover-background": "#1c2c3c",
        "input-cursor-background": "#a4adb8",
        "input-cursor-foreground": "#0b1016",
        "input-selection-background": "#284563",
        "input-selection-foreground": "#e0e2e5",
        "scrollbar": "#2c3d50",
        "scrollbar-hover": "#587594",
        "scrollbar-active": "#809fbe",
        "finder-focus-border": "#587594",
    },
)
# 三套低飽和配色共用元件樣式；色彩集中設定，切換時不改動搜尋資料。
WARM_THEME = replace(
    BLUE_THEME,
    name="file-finder-warm",
    primary="#ab9d87", secondary="#a49b8d", accent="#ab9d87",
    foreground="#d8d2c8", background="#141210", surface="#1c1915", panel="#25211b",
    variables={**BLUE_THEME.variables,
        "text-muted": "#a49b8d", "border-blurred": "#3b342b", "border": "#ab9d87",
        "finder-focus-border": "#756957",
        "block-cursor-background": "#40372b", "block-cursor-foreground": "#eee6d8",
        "block-cursor-blurred-background": "#302b24", "block-cursor-blurred-foreground": "#c1b6a6",
        "block-hover-background": "#2c2720", "input-cursor-background": "#c1b6a6",
        "input-cursor-foreground": "#141210", "input-selection-background": "#40372b",
        "input-selection-foreground": "#eee6d8", "scrollbar": "#3b342b",
        "scrollbar-hover": "#756957", "scrollbar-active": "#ab9d87",
    },
)
SAGE_THEME = replace(
    BLUE_THEME,
    name="file-finder-sage",
    primary="#8fa497", secondary="#95a299", accent="#8fa497",
    foreground="#d0d8d2", background="#101512", surface="#171e19", panel="#202922",
    variables={**BLUE_THEME.variables,
        "text-muted": "#95a299", "border-blurred": "#303e34", "border": "#8fa497",
        "finder-focus-border": "#61786a",
        "block-cursor-background": "#2e4235", "block-cursor-foreground": "#e0ece3",
        "block-cursor-blurred-background": "#26332b", "block-cursor-blurred-foreground": "#b2c3b7",
        "block-hover-background": "#253029", "input-cursor-background": "#b2c3b7",
        "input-cursor-foreground": "#101512", "input-selection-background": "#2e4235",
        "input-selection-foreground": "#e0ece3", "scrollbar": "#303e34",
        "scrollbar-hover": "#61786a", "scrollbar-active": "#8fa497",
    },
)
THEME_OPTIONS = (
    ("黑灰霧藍", BLUE_THEME),
    ("暖灰米色", WARM_THEME),
    ("深灰鼠尾草", SAGE_THEME),
)
