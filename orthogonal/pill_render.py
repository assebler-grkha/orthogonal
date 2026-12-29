"""Pill layout and antialiased rendering with Pillow."""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from orthogonal.config import PILL_ANIMATIONS
from orthogonal.pill_views import PillViewsMixin
from orthogonal.pill_theme import (
    ACCENT_MID,
    ANSWER_HOLD_SECONDS,
    ANSWER_SIZE,
    ACTIVE_BORDER,
    CHIP,
    CHIP_BORDER,
    DARK,
    EXPANDED_SIZE,
    FONT_DIR,
    GREEN,
    INFO_BG,
    INFO_BORDER,
    MARGIN,
    MUTED,
    SCALE,
    SMALL_SIZE,
    SURFACE,
    SURFACE_BORDER,
    TEXT,
    _FONTS,
)


class PillRenderer(PillViewsMixin):
    def __init__(self, animation: str = "dots", hotkey: str = "Ctrl+Alt+Space") -> None:
        self._animation = animation if animation in PILL_ANIMATIONS else "dots"
        self._hotkey = hotkey
        self._phase = ""
        self._answer_until = 0.0
        self._answer_key: tuple[Any, str] | None = None
        self._listen_started = 0.0
        self._buttons: dict[str, tuple[int, int, int, int]] = {}
        self._fonts: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}
        self._shadows: dict[tuple[int, int, int], Image.Image] = {}
        self._draw: ImageDraw.ImageDraw | None = None

    def set_animation(self, animation: str) -> None:
        self._animation = animation if animation in PILL_ANIMATIONS else "dots"

    def set_hotkey(self, hotkey: str) -> None:
        self._hotkey = hotkey

    def button_at(self, x: int, y: int) -> str | None:
        for name, (left, top, right, bottom) in self._buttons.items():
            if left <= x < right and top <= y < bottom:
                return name
        return None

    def next_change_at(self, now: float) -> float:
        if self._phase == "idle" and self._answer_until > now:
            return self._answer_until
        return 0.0

    def is_animated(self, snapshot: dict[str, Any]) -> bool:
        return str(snapshot.get("phase") or "idle") in (
            "listening",
            "transcribing",
            "thinking",
            "acting",
            "speaking",
        )

    def render(self, snapshot: dict[str, Any], now: float) -> Image.Image:
        phase = str(snapshot.get("phase") or "idle")
        view = self._resolve_view(snapshot, now)
        if view == "listening":
            width, height, radius = EXPANDED_SIZE
        elif view == "answer":
            width, height, radius = ANSWER_SIZE
        else:
            width, height, radius = SMALL_SIZE
        self._buttons = {}
        active = self.is_animated(snapshot)
        border_on = self._animation == "border" and active
        outline = ACTIVE_BORDER if border_on else SURFACE_BORDER

        hi = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
        hd = ImageDraw.Draw(hi)
        self._draw = hd
        hd.rounded_rectangle(
            (0, 0, width * SCALE - 1, height * SCALE - 1),
            radius=radius * SCALE,
            fill=(*SURFACE, 255),
            outline=outline,
            width=max(2, round(1.2 * SCALE)),
        )
        if view == "listening":
            self._draw_expanded(hd, snapshot, now)
        elif view == "busy":
            self._draw_busy(hd, phase)
        elif view == "answer":
            self._draw_answer(hd, snapshot, phase)
        else:
            self._draw_idle(hd)
        if border_on:
            elapsed = now - self._listen_started if view == "listening" else now
            self._draw_border_comet(hd, width, height, radius, elapsed)

        pill = hi.resize((width, height), Image.Resampling.LANCZOS)
        frame = self._shadow(width, height, radius).copy()
        frame.alpha_composite(pill, (MARGIN, MARGIN))
        return frame

    @staticmethod
    def encode(frame: Image.Image) -> bytes:
        r, g, b, a = frame.split()
        premultiplied = ImageChops.multiply(Image.merge("RGB", (r, g, b)), a.convert("RGB"))
        pr, pg, pb = premultiplied.split()
        return Image.merge("RGBA", (pb, pg, pr, a)).tobytes()

    def _resolve_view(self, snapshot: dict[str, Any], now: float) -> str:
        phase = str(snapshot.get("phase") or "idle")
        reply = str(snapshot.get("reply_text") or "").strip()
        key = (snapshot.get("turn_id"), reply)
        if phase != self._phase:
            previous = self._phase
            if phase == "listening":
                self._listen_started = now
                self._answer_until = 0.0
            elif phase in ("transcribing", "thinking", "acting"):
                self._answer_until = 0.0
            elif phase == "speaking":
                self._answer_until = now + ANSWER_HOLD_SECONDS
                self._answer_key = key
            elif phase == "idle" and reply and previous in ("speaking", "thinking", "acting", "transcribing"):
                self._answer_until = now + ANSWER_HOLD_SECONDS
                self._answer_key = key
            self._phase = phase
        # Updates can coalesce (e.g. no TTS: thinking -> idle), so key on the reply itself.
        if phase == "idle" and reply and key != self._answer_key:
            self._answer_key = key
            self._answer_until = now + ANSWER_HOLD_SECONDS
        if phase == "listening":
            return "listening"
        if phase in ("transcribing", "thinking", "acting"):
            return "busy"
        if phase in ("speaking", "error"):
            return "answer"
        if phase == "idle" and reply and self._answer_until > now:
            return "answer"
        if phase == "idle":
            self._answer_until = 0.0
        return "idle"

    def _shadow(self, width: int, height: int, radius: int) -> Image.Image:
        key = (width, height, radius)
        cached = self._shadows.get(key)
        if cached is not None:
            return cached
        size = (width + 2 * MARGIN, height + 2 * MARGIN)
        mask = Image.new("L", size, 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle(
            (MARGIN, MARGIN + 8, MARGIN + width, MARGIN + height + 8),
            radius=radius,
            fill=0x66,
        )
        mask = mask.filter(ImageFilter.GaussianBlur(9))
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        shadow.putalpha(mask)
        self._shadows[key] = shadow
        return shadow

    def _font(self, style: str, size: float) -> ImageFont.FreeTypeFont:
        key = (style, round(size * SCALE))
        cached = self._fonts.get(key)
        if cached is None:
            cached = ImageFont.truetype(f"{FONT_DIR}\\{_FONTS[style]}", key[1])
            self._fonts[key] = cached
        return cached

    def _text(
        self,
        x: float,
        y: float,
        text: str,
        style: str,
        size: float,
        color: tuple[int, int, int],
        anchor: str = "la",
    ) -> None:
        draw = self._draw
        if draw is None:
            return
        draw.text(
            (round(x * SCALE), round(y * SCALE)),
            text,
            font=self._font(style, size),
            fill=(*color, 255),
            anchor=anchor,
        )

    def _text_width(self, draw: ImageDraw.ImageDraw, text: str, style: str, size: float) -> float:
        return draw.textlength(text, font=self._font(style, size)) / SCALE

    def _rr(
        self,
        draw: ImageDraw.ImageDraw,
        x: float,
        y: float,
        width: float,
        height: float,
        radius: float,
        fill: tuple[int, int, int, int] | tuple[int, int, int] | None = None,
        outline: tuple[int, int, int, int] | tuple[int, int, int] | None = None,
        line_width: float = 1.0,
    ) -> None:
        box = (
            round(x * SCALE),
            round(y * SCALE),
            round((x + width) * SCALE) - 1,
            round((y + height) * SCALE) - 1,
        )
        draw.rounded_rectangle(
            box,
            radius=round(radius * SCALE),
            fill=fill,
            outline=outline,
            width=max(1, round(line_width * SCALE)),
        )

    def _brand(self, draw: ImageDraw.ImageDraw, x: float, y: float, size: float) -> None:
        self._rr(draw, x, y, size, size, 12, fill=(*TEXT, 255))
        center_x = x + size / 2
        center_y = y + size / 2
        arm = round(size * 0.44)
        thick = max(3.0, round(size * 0.11))
        self._rr(draw, center_x - arm / 2, center_y - thick / 2, arm, thick, thick / 2, fill=(*DARK, 255))
        self._rr(draw, center_x - thick / 2, center_y - arm / 2, thick, arm, thick / 2, fill=(*DARK, 255))

    def _hotkey_chip(
        self, draw: ImageDraw.ImageDraw, x: float, y: float, width: float, height: float
    ) -> None:
        self._rr(draw, x, y, width, height, 12, fill=(*CHIP, 255), outline=CHIP_BORDER)
        label = self._hotkey or "Хоткей выкл"
        style = "mono" if self._hotkey else "regular"
        self._text(x + width / 2, y + height / 2, label, style, 10, MUTED, "mm")

    def _draw_idle(self, draw: ImageDraw.ImageDraw) -> None:
        self._brand(draw, 18, 18, 36)
        self._text(66, 18, "Орто", "semibold", 16, TEXT)
        draw.ellipse(
            (round(67 * SCALE), round(43 * SCALE), round(73 * SCALE) - 1, round(49 * SCALE) - 1),
            fill=(*GREEN, 255),
        )
        self._text(78, 38, "Готов слушать", "regular", 12, MUTED)
        label = self._hotkey or "Хоткей выкл"
        style = "mono" if self._hotkey else "regular"
        width = max(124.0, self._text_width(draw, label, style, 10) + 20)
        self._hotkey_chip(draw, SMALL_SIZE[0] - 18 - width, 21, width, 30)

    def _draw_busy(self, draw: ImageDraw.ImageDraw, phase: str) -> None:
        statuses = {
            "transcribing": ("Распознаю речь…", "Hex"),
            "thinking": ("Думаю…", "OpenCode"),
            "acting": ("Выполняю действие…", "OpenCode"),
        }
        status, chip_text = statuses.get(phase, ("Думаю…", "OpenCode"))
        self._brand(draw, 18, 18, 36)
        self._text(66, 18, "Орто", "semibold", 16, TEXT)
        self._text(66, 38, status, "regular", 12, MUTED)
        width = max(52.0, self._text_width(draw, chip_text, "mono", 10) + 24)
        x = SMALL_SIZE[0] - 18 - width
        self._rr(draw, x, 23, width, 26, 12, fill=(*INFO_BG, 255), outline=(*INFO_BORDER, 255))
        self._text(x + width / 2, 36, chip_text, "mono", 10, ACCENT_MID, "mm")

    def _fit(self, draw: ImageDraw.ImageDraw, text: str, style: str, size: float, max_width: float) -> str:
        if self._text_width(draw, text, style, size) <= max_width:
            return text
        trimmed = text
        while trimmed and self._text_width(draw, f"{trimmed}…", style, size) > max_width:
            trimmed = trimmed[:-1]
        return f"{trimmed}…" if trimmed else "…"

    def _wrap(
        self,
        draw: ImageDraw.ImageDraw,
        text: str,
        style: str,
        size: float,
        max_width: float,
        max_lines: int,
    ) -> list[str]:
        lines: list[str] = []
        for paragraph in text.splitlines() or [""]:
            current = ""
            for word in paragraph.split():
                candidate = f"{current} {word}".strip()
                if not current or self._text_width(draw, candidate, style, size) <= max_width:
                    current = candidate
                else:
                    lines.append(current)
                    current = word
            lines.append(current)
        if len(lines) <= max_lines:
            return [self._fit(draw, line, style, size, max_width) for line in lines]
        kept = lines[:max_lines]
        kept[-1] = self._fit(draw, f"{kept[-1]} …", style, size, max_width)
        return kept
