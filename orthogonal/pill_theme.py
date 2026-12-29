"""OpenCode-style palette and fonts shared by the pill renderer."""

from __future__ import annotations

MARGIN = 16
SCALE = 2
ANSWER_HOLD_SECONDS = 12.0
SMALL_SIZE = (252, 44, 22)
ACTIVE_SIZE = (360, 128, 28)
ANSWER_SIZE = ACTIVE_SIZE
EXPANDED_SIZE = ACTIVE_SIZE

SURFACE = (32, 32, 34)
CHIP = (24, 24, 26)
CANCEL = (46, 46, 48)
TEXT = (242, 242, 242)
WHITE = (255, 255, 255)
MUTED = (174, 174, 174)
FAINT = (128, 128, 128)
DARK = (22, 22, 22)
ACCENT = (59, 92, 246)
ACCENT_MID = (118, 152, 253)
ACCENT_LIGHT = (162, 188, 255)
GREEN = (107, 213, 134)
INFO_BG = (2, 25, 69)
INFO_BORDER = (44, 71, 200)
VOICE_BG = (20, 54, 29)
VOICE_BORDER = (29, 120, 60)
CANCEL_BORDER = (74, 74, 74)
FONT_DIR = r"C:\Windows\Fonts"

_FONTS = {
    "regular": "segoeui.ttf",
    "semibold": "seguisb.ttf",
    "mono": "CascadiaMono.ttf",
}


def _blend(bg: tuple[int, int, int], fg: tuple[int, int, int], alpha: float) -> tuple[int, int, int, int]:
    return (
        round(bg[0] + (fg[0] - bg[0]) * alpha),
        round(bg[1] + (fg[1] - bg[1]) * alpha),
        round(bg[2] + (fg[2] - bg[2]) * alpha),
        255,
    )


SURFACE_BORDER = _blend(SURFACE, WHITE, 0.08)
ACTIVE_BORDER = _blend(SURFACE, WHITE, 0.13)
CHIP_BORDER = _blend(CHIP, WHITE, 0.07)
DIVIDER = _blend(SURFACE, WHITE, 0.07)
