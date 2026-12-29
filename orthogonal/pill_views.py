"""Expanded, answer and border-comet drawing for the pill."""

from __future__ import annotations

from typing import Any

from PIL import ImageDraw

from orthogonal.pill_animation import border_segments, dot_wave, line_waves
from orthogonal.pill_theme import (
    ACCENT,
    ACCENT_LIGHT,
    ACCENT_MID,
    CANCEL,
    CANCEL_BORDER,
    DIVIDER,
    FAINT,
    GREEN,
    MARGIN,
    MUTED,
    SCALE,
    SMALL_SIZE,
    TEXT,
    VOICE_BG,
    VOICE_BORDER,
    WHITE,
)


class PillViewsMixin:
    def _draw_answer(self, draw: ImageDraw.ImageDraw, snapshot: dict[str, Any], phase: str) -> None:
        is_error = phase == "error"
        self._brand(draw, 18, 23, 30)
        title = "Орто · ошибка" if is_error else "Орто · ответ"
        self._text(58, 38, title, "semibold", 13, TEXT, "lm")
        if is_error:
            chip_text = "Ошибка"
            chip_width = max(68.0, round(self._text_width(draw, chip_text, "regular", 11)) + 36)
            self._chip(
                SMALL_SIZE[0] - 18 - chip_width,
                25,
                chip_width,
                chip_text,
                (CANCEL, (84, 84, 84), TEXT, MUTED),
            )
            reply_text = str(snapshot.get("error") or "").strip()
        else:
            speaking = phase == "speaking"
            chip_text = "Озвучиваю" if speaking else "Ответ"
            chip_width = max(64.0, round(self._text_width(draw, chip_text, "regular", 11)) + 36)
            self._chip(
                SMALL_SIZE[0] - 18 - chip_width,
                25,
                chip_width,
                chip_text,
                (VOICE_BG, VOICE_BORDER, GREEN, GREEN),
            )
            partial = str(snapshot.get("partial") or "").strip()
            reply_text = partial if speaking and partial else str(snapshot.get("reply_text") or "").strip()
        lines = self._wrap(draw, reply_text or "…", "semibold", 16, 328.0, 2)
        for index, line in enumerate(lines):
            self._text(18, 59 + index * 22, line, "semibold", 16, TEXT)

    def _chip(
        self,
        x: float,
        y: float,
        width: float,
        label: str,
        colors: tuple[tuple[int, int, int], ...],
    ) -> None:
        background, border, dot, text_color = colors
        draw = self._draw
        if draw is None:
            return
        self._rr(draw, x, y, width, 26, 13, fill=(*background, 255), outline=(*border, 255))
        draw.ellipse(
            (
                round((x + 13) * SCALE),
                round((y + 10.5) * SCALE),
                round((x + 18) * SCALE) - 1,
                round((y + 15.5) * SCALE) - 1,
            ),
            fill=(*dot, 255),
        )
        self._text(x + 23, y + 13, label, "regular", 11, text_color, "lm")

    def _draw_expanded(self, draw: ImageDraw.ImageDraw, snapshot: dict[str, Any], now: float) -> None:
        self._brand(draw, 24, 24, 36)
        self._text(70, 24, "ОРТО", "mono", 10, ACCENT_LIGHT)
        self._text(70, 39, "Слушаю…", "semibold", 16, TEXT)
        for column in range(2):
            for row in range(3):
                cx = 490 + column * 8
                cy = 34 + row * 7
                draw.ellipse(
                    (
                        round(cx * SCALE),
                        round(cy * SCALE),
                        round((cx + 3) * SCALE) - 1,
                        round((cy + 3) * SCALE) - 1,
                    ),
                    fill=(*FAINT, 255),
                )
        elapsed = max(0.0, now - self._listen_started)
        timer = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
        self._text(582, 42, timer, "mono", 12, MUTED, "rm")
        self._hotkey_chip(draw, 590, 26, 134, 32)

        if self._animation == "line":
            colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
            widths = (2.0, 2.2, 2.6)
            for points, color, line_width in zip(line_waves(elapsed), colors, widths, strict=True):
                scaled = [((24 + x) * SCALE, (76 + y) * SCALE) for x, y in points]
                draw.line(scaled, fill=(*color, 255), width=round(line_width * SCALE), joint="curve")
        elif self._animation == "dots":
            for cx, cy, radius, peak in dot_wave(elapsed):
                px = (24 + cx) * SCALE
                py = (76 + cy) * SCALE
                r = radius * SCALE
                color = ACCENT_LIGHT if peak else ACCENT_MID
                draw.ellipse((px - r, py - r, px + r, py + r), fill=(*color, 255))

        draw.ellipse(
            (round(24 * SCALE), round(148 * SCALE), round(29 * SCALE) - 1, round(153 * SCALE) - 1),
            fill=(*ACCENT, 255),
        )
        self._text(36, 150, "РАСПОЗНАЁТСЯ", "mono", 10, MUTED, "lm")
        self._text(724, 150, "ru-RU", "mono", 10, MUTED, "rm")
        transcript = str(snapshot.get("user_text") or "").strip()
        fallback = not transcript
        line = self._fit(draw, transcript or "Говорите — запись идёт…", "regular", 20, 700.0)
        self._text(24, 162, line, "regular", 20, MUTED if fallback else TEXT)
        draw.rectangle(
            (24 * SCALE, 200 * SCALE, 724 * SCALE, 200 * SCALE + SCALE - 1),
            fill=DIVIDER,
        )
        self._rr(draw, 24, 212, 166, 40, 20, fill=(*ACCENT, 255))
        self._rr(draw, 40, 227, 10, 10, 2, fill=(*WHITE, 255))
        self._text(62, 232, "Завершить запись", "semibold", 13, WHITE, "lm")
        self._rr(draw, 202, 212, 114, 40, 20, fill=(*CANCEL, 255), outline=CANCEL_BORDER)
        for x1, y1, x2, y2 in ((218, 227, 228, 237), (228, 227, 218, 237)):
            draw.line(
                (round(x1 * SCALE), round(y1 * SCALE), round(x2 * SCALE), round(y2 * SCALE)),
                fill=(*TEXT, 255),
                width=max(1, round(1.5 * SCALE)),
            )
        self._text(240, 232, "Отменить", "semibold", 13, TEXT, "lm")
        self._text(360, 232, "Хоткей или кнопка завершат запись", "regular", 12, MUTED, "lm")
        self._buttons = {
            "finish": (MARGIN + 24, MARGIN + 212, MARGIN + 190, MARGIN + 252),
            "cancel": (MARGIN + 202, MARGIN + 212, MARGIN + 316, MARGIN + 252),
        }

    def _draw_border_comet(
        self,
        draw: ImageDraw.ImageDraw,
        width: int,
        height: int,
        radius: int,
        elapsed: float,
    ) -> None:
        segments = border_segments(elapsed, width - 2, height - 2, radius - 1)
        colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
        widths = (2.4, 2.6, 2.8)
        for points, color, line_width in zip(segments, colors, widths, strict=True):
            scaled = [((x + 1) * SCALE, (y + 1) * SCALE) for x, y in points]
            draw.line(scaled, fill=(*color, 255), width=round(line_width * SCALE), joint="curve")
