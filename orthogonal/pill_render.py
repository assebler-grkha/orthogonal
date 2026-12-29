"""Pill layout and antialiased rendering with Pillow."""

from __future__ import annotations

import math
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from orthogonal.config import PILL_ANIMATIONS
from orthogonal.pill_transition import TRANSITION_SECONDS, PillTransitionMixin
from orthogonal.pill_views import PillViewsMixin
from orthogonal.pill_theme import (
    ACCENT_LIGHT,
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
    _blend,
)


class PillRenderer(PillViewsMixin, PillTransitionMixin):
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
        self._view = ""
        self._pill: Image.Image | None = None
        self._size = (0, 0, 0)
        self._transition_from: tuple[Image.Image, int, int, int] | None = None
        self._transition_start = 0.0
        self._transition_until = 0.0
        self._now = 0.0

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

    def frame_interval(self, snapshot: dict[str, Any]) -> float:
        if self._transition_until > self._now:
            return 1 / 30
        phase = str(snapshot.get("phase") or "idle")
        if self.is_animated(snapshot):
            return 1 / 30
        if phase == "error":
            return 0.0
        return 1 / 10

    def render(self, snapshot: dict[str, Any], now: float) -> Image.Image:
        self._now = now
        phase = str(snapshot.get("phase") or "idle")
        view = self._resolve_view(snapshot, now)
        level = max(0.0, min(1.0, float(snapshot.get("level") or 0.0)))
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
        if view == "idle":
            breath = 0.5 + 0.5 * math.sin(now * 1.7)
            outline = _blend(SURFACE, ACCENT_MID, 0.03 + 0.07 * breath)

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
            self._draw_expanded(hd, snapshot, now, level)
        elif view == "busy":
            self._draw_busy(hd, phase, now)
        elif view == "answer":
            self._draw_answer(hd, snapshot, phase, now)
        else:
            self._draw_idle(hd, now)
        if border_on:
            elapsed = now - self._listen_started if view == "listening" else now
            self._draw_border_comet(hd, width, height, radius, elapsed, level)

        pill = hi.resize((width, height), Image.Resampling.LANCZOS)
        if self._view and view != self._view and self._pill is not None:
            self._transition_from = (self._pill, *self._size)
            self._transition_start = now
            self._transition_until = now + TRANSITION_SECONDS
        first_frame = not self._view
        self._view = view
        self._pill = pill
        self._size = (width, height, radius)
        if not first_frame and self._transition_from is not None and now < self._transition_until:
            return self._transition_frame(pill, width, height, radius, now, outline)
        self._transition_from = None
        self._transition_until = 0.0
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

    def _shadow(self, width: int, height: int, radius: int, cache: bool = True) -> Image.Image:
        key = (width, height, radius)
        cached = self._shadows.get(key) if cache else None
        if cached is not None:
            return cached
        size = (width + 2 * MARGIN, height + 2 * MARGIN)
        mask = Image.new("L", size, 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.rounded_rectangle(
            (MARGIN, MARGIN + 5, MARGIN + width, MARGIN + height + 5),
            radius=radius,
            fill=0x3C,
        )
        mask = mask.filter(ImageFilter.GaussianBlur(8))
        shadow = Image.new("RGBA", size, (0, 0, 0, 0))
        shadow.putalpha(mask)
        if cache:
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
        self._rr(draw, x, y, size, size, max(6.0, round(size * 0.32)), fill=(*TEXT, 255))
        center_x = x + size / 2
        center_y = y + size / 2
        arm = round(size * 0.44)
        thick = max(2.0, round(size * 0.11))
        self._rr(draw, center_x - arm / 2, center_y - thick / 2, arm, thick, thick / 2, fill=(*DARK, 255))
        self._rr(draw, center_x - thick / 2, center_y - arm / 2, thick, arm, thick / 2, fill=(*DARK, 255))

    def _hotkey_chip(
        self, draw: ImageDraw.ImageDraw, x: float, y: float, width: float, height: float
    ) -> None:
        self._rr(draw, x, y, width, height, height / 2, fill=(*CHIP, 255), outline=CHIP_BORDER)
        label = self._hotkey or "Хоткей выкл"
        style = "mono" if self._hotkey else "regular"
        size = 9 if height <= 24 else 10
        self._text(x + width / 2, y + height / 2, label, style, size, MUTED, "mm")

    def _draw_idle(self, draw: ImageDraw.ImageDraw, now: float) -> None:
        self._brand(draw, 12, 11, 22)
        self._text(42, 22, "Орто", "semibold", 13, TEXT, "lm")
        pulse = 0.5 + 0.5 * math.sin(now * 2.2)
        soft = 4.2 + 1.6 * pulse
        dot_x, dot_y = 85.0, 22.0
        draw.ellipse(
            (
                round((dot_x - soft) * SCALE),
                round((dot_y - soft) * SCALE),
                round((dot_x + soft) * SCALE),
                round((dot_y + soft) * SCALE),
            ),
            fill=_blend(SURFACE, GREEN, 0.16 + 0.10 * pulse),
        )
        draw.ellipse(
            (
                round((dot_x - 2.2) * SCALE),
                round((dot_y - 2.2) * SCALE),
                round((dot_x + 2.2) * SCALE),
                round((dot_y + 2.2) * SCALE),
            ),
            fill=(*GREEN, 255),
        )
        label = self._hotkey or "Хоткей выкл"
        style = "mono" if self._hotkey else "regular"
        width = max(86.0, self._text_width(draw, label, style, 9) + 16)
        self._hotkey_chip(draw, SMALL_SIZE[0] - 10 - width, 10, width, 24)

    def _draw_busy(self, draw: ImageDraw.ImageDraw, phase: str, now: float) -> None:
        statuses = {
            "transcribing": ("Распознаю…", "Hex"),
            "thinking": ("Думаю…", "OpenCode"),
            "acting": ("Выполняю…", "OpenCode"),
        }
        status, chip_text = statuses.get(phase, ("Думаю…", "OpenCode"))
        self._brand(draw, 12, 11, 22)
        self._text(42, 22, "Орто", "semibold", 13, TEXT, "lm")
        self._text(82, 22, status, "regular", 10, MUTED, "lm")
        dots_x = 82 + self._text_width(draw, status, "regular", 10) + 7
        for index in range(3):
            strength = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(now * 5.0 - index * 0.9))
            radius = 1.1 + 0.35 * strength
            cx = dots_x + index * 5.0
            color = _blend(SURFACE, ACCENT_LIGHT, strength)
            draw.ellipse(
                (
                    round((cx - radius) * SCALE),
                    round((22 - radius) * SCALE),
                    round((cx + radius) * SCALE),
                    round((22 + radius) * SCALE),
                ),
                fill=color,
            )
        width = max(44.0, self._text_width(draw, chip_text, "mono", 9) + 14)
        x = SMALL_SIZE[0] - 10 - width
        self._rr(draw, x, 11, width, 22, 11, fill=(*INFO_BG, 255), outline=(*INFO_BORDER, 255))
        self._text(x + width / 2, 22, chip_text, "mono", 9, ACCENT_MID, "mm")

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
