"""Terminal colour themes and colour-capability detection."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Optional

ANSI = {
    "black": "\033[30m",
    "red": "\033[31m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "blue": "\033[34m",
    "magenta": "\033[35m",
    "purple": "\033[35m",
    "cyan": "\033[36m",
    "white": "\033[37m",
    "bright_black": "\033[90m",
    "bright_red": "\033[91m",
    "bright_green": "\033[92m",
    "bright_yellow": "\033[93m",
    "bright_blue": "\033[94m",
    "bright_magenta": "\033[95m",
    "bright_cyan": "\033[96m",
    "bright_white": "\033[97m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "reset": "\033[0m",
}


@dataclass(frozen=True)
class Theme:
    name: str
    primary: str = "cyan"
    secondary: str = "green"
    accent: str = "purple"
    success: str = "green"
    warning: str = "yellow"
    error: str = "red"
    info: str = "blue"
    muted: str = "bright_black"
    highlight: str = "white"

    def color(self, role: str) -> str:
        mapping = {
            "primary": self.primary,
            "secondary": self.secondary,
            "accent": self.accent,
            "success": self.success,
            "warning": self.warning,
            "error": self.error,
            "info": self.info,
            "muted": self.muted,
            "highlight": self.highlight,
        }
        return mapping.get(role, self.highlight)


THEMES: Mapping[str, Theme] = {
    "kali-dark": Theme("kali-dark", primary="cyan", secondary="green", accent="purple", success="green", warning="yellow", error="red", info="blue", muted="bright_black", highlight="white"),
    "cyber-blue": Theme("cyber-blue", primary="bright_blue", secondary="cyan", accent="magenta", success="green", warning="yellow", error="bright_red", info="cyan", muted="bright_black", highlight="bright_white"),
    "matrix-green": Theme("matrix-green", primary="green", secondary="bright_green", accent="yellow", success="bright_green", warning="yellow", error="red", info="green", muted="green", highlight="white"),
    "midnight-purple": Theme("midnight-purple", primary="magenta", secondary="bright_magenta", accent="cyan", success="green", warning="yellow", error="red", info="blue", muted="bright_black", highlight="white"),
    "classic-terminal": Theme("classic-terminal", primary="white", secondary="green", accent="yellow", success="green", warning="yellow", error="red", info="cyan", muted="bright_black", highlight="white"),
    "high-contrast": Theme("high-contrast", primary="bright_cyan", secondary="bright_green", accent="bright_magenta", success="bright_green", warning="bright_yellow", error="bright_red", info="bright_blue", muted="bright_white", highlight="bright_white"),
    "minimal": Theme("minimal", primary="white", secondary="white", accent="bright_black", success="green", warning="yellow", error="red", info="cyan", muted="bright_black", highlight="white"),
}


def get_theme(name: Optional[str] = None) -> Theme:
    if name and name.lower() in THEMES:
        return THEMES[name.lower()]
    return THEMES["kali-dark"]


def supports_color(color_mode: str = "auto") -> bool:
    mode = (color_mode or "auto").lower()
    if mode == "never":
        return False
    if mode == "always":
        return True
    if os.environ.get("NO_COLOR"):
        return False
    if os.environ.get("TERM", "") == "dumb":
        return False
    return hasattr(os, "isatty") and os.isatty(1)
