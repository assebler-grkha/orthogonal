"""Expanded, answer, busy and border-comet drawing for the compact pill."""

from __future__ import annotations

import math
from typing import Any

from PIL import ImageDraw

from orthogonal.pill_animation import (
    border_segments,
    dot_wave,
    line_waves,
    orb_particles,
    sonar_rings,
)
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
    SURFACE,
    TEXT,
    WHITE,
    VOICE_BG,
    VOICE_BORDER,
    _blend,
)

ANSWER_BRAND = 24
EXPANDED_BRAND = 26
VIEW_X = 16
VIEW_Y = 48
VIEW_W = 468
VIEW_H = 40


class PillViewsMixin:
    def _draw_answer(
        self,
        draw: ImageDraw.ImageDraw,
        snapshot: dict[str, Any],
        phase: str,
        now: float,
    ) -> None:
        del now
        is_error = phase == "error"
        self._brand(draw, 14, 16, ANSWER_BRAND)
        title = "Орто · ошибка" if is_error else "Орто · ответ"
        self._text(46, 28, title, "semibold", 12, TEXT, "lm")
        if is_error:
            chip_text = "Ошибка"
            chip_width = max(54.0, round(self._text_width(draw, chip_text, "regular", 10)) + 28)
            self._chip(
                340 - 14 - chip_width,
                17,
                chip_width,
                chip_text,
                (CANCEL, (84, 84, 84), TEXT, MUTED),
            )
            reply_text = str(snapshot.get("error") or "").strip()
        else:
            speaking = phase == "speaking"
            chip_text = "Озвучиваю" if speaking else "Ответ"
            chip_width = max(54.0, round(self._text_width(draw, chip_text, "regular", 10)) + 28)
            self._chip(
                340 - 14 - chip_width,
                17,
                chip_width,
                chip_text,
                (VOICE_BG, VOICE_BORDER, GREEN, GREEN),
            )
            partial = str(snapshot.get("partial") or "").strip()
            reply_text = partial if speaking and partial else str(snapshot.get("reply_text") or "").strip()
        lines = self._wrap(draw, reply_text or "…", "semibold", 14, 312.0, 2)
        for index, line in enumerate(lines):
            self._text(14, 46 + index * 19, line, "semibold", 14, TEXT)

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
        self._rr(draw, x, y, width, 22, 11, fill=(*background, 255), outline=(*border, 255))
        draw.ellipse(
            (
                round((x + 10) * SCALE),
                round((y + 9) * SCALE),
                round((x + 14) * SCALE) - 1,
                round((y + 13) * SCALE) - 1,
            ),
            fill=(*dot, 255),
        )
        self._text(x + 18, y + 11, label, "regular", 10, text_color, "lm")

    def _draw_expanded(
        self, draw: ImageDraw.ImageDraw, snapshot: dict[str, Any], now: float, level: float
    ) -> None:
        self._brand(draw, 16, 14, EXPANDED_BRAND)
        self._text(50, 14, "ОРТО", "mono", 9, ACCENT_LIGHT)
        self._text(50, 24, "Слушаю…", "semibold", 14, TEXT)
        for column in range(2):
            for row in range(3):
                cx = 322 + column * 7
                cy = 20 + row * 6
                draw.ellipse(
                    (
                        round(cx * SCALE),
                        round(cy * SCALE),
                        round((cx + 2.5) * SCALE) - 1,
                        round((cy + 2.5) * SCALE) - 1,
                    ),
                    fill=(*FAINT, 255),
                )
        elapsed = max(0.0, now - self._listen_started)
        timer = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
        self._text(374, 26, timer, "mono", 9, MUTED, "rm")
        hotkey_width = max(
            92.0,
            self._text_width(draw, self._hotkey or "Хоткей выкл", "mono" if self._hotkey else "regular", 9)
            + 16,
        )
        self._hotkey_chip(draw, 500 - 16 - hotkey_width, 14, hotkey_width, 24)
        self._draw_visualizer(draw, elapsed, level)

        draw.ellipse(
            (round(18 * SCALE), round(95 * SCALE), round(22 * SCALE) - 1, round(99 * SCALE) - 1),
            fill=(*ACCENT, 255),
        )
        self._text(27, 97, "РАСПОЗНАЁТСЯ", "mono", 9, MUTED, "lm")
        self._text(484, 97, "ru-RU", "mono", 9, MUTED, "rm")
        transcript = str(snapshot.get("user_text") or "").strip()
        fallback = not transcript
        line = self._fit(draw, transcript or "Говорите — запись идёт…", "regular", 16, 468.0)
        self._text(16, 101, line, "regular", 16, MUTED if fallback else TEXT)
        draw.rectangle(
            (16 * SCALE, 130 * SCALE, 484 * SCALE, 130 * SCALE + SCALE - 1),
            fill=DIVIDER,
        )
        self._rr(draw, 16, 138, 144, 32, 16, fill=(*ACCENT, 255))
        self._rr(draw, 28, 150, 8, 8, 2, fill=(*WHITE, 255))
        self._text(44, 154, "Завершить запись", "semibold", 12, WHITE, "lm")
        self._rr(draw, 168, 138, 88, 32, 16, fill=(*CANCEL, 255), outline=CANCEL_BORDER)
        for x1, y1, x2, y2 in ((178, 150, 186, 158), (186, 150, 178, 158)):
            draw.line(
                (round(x1 * SCALE), round(y1 * SCALE), round(x2 * SCALE), round(y2 * SCALE)),
                fill=(*TEXT, 255),
                width=max(1, round(1.5 * SCALE)),
            )
        self._text(192, 154, "Отменить", "semibold", 12, TEXT, "lm")
        self._text(484, 154, "ESC — отмена", "regular", 11, MUTED, "rm")
        self._buttons = {
            "finish": (MARGIN + 16, MARGIN + 138, MARGIN + 160, MARGIN + 170),
            "cancel": (MARGIN + 168, MARGIN + 138, MARGIN + 256, MARGIN + 170),
        }

    def _draw_visualizer(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        painters = {
            "line": self._draw_line,
            "dots": self._draw_dots,
            "sonar": self._draw_sonar,
            "orb": self._draw_orb,
        }
        painter = painters.get(self._animation)
        if painter is not None:
            painter(draw, elapsed, level)

    def _draw_line(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
        widths = (1.8, 2.0, 2.4)
        energy = 0.7 + 0.52 * level
        center = VIEW_H / 2
        waves = line_waves(elapsed, VIEW_W, VIEW_H)
        for points, color, line_width in zip(waves, colors, widths, strict=True):
            scaled = [
                ((VIEW_X + x) * SCALE, (VIEW_Y + center + (y - center) * energy) * SCALE) for x, y in points
            ]
            draw.line(
                scaled,
                fill=(*color, 255),
                width=round((line_width + 0.35 * level) * SCALE),
                joint="curve",
            )
        front = waves[-1]
        speed = 110.0 + 150.0 * level
        index = round(((elapsed * speed) % VIEW_W) / VIEW_W * (len(front) - 1))
        hx = (VIEW_X + front[index][0]) * SCALE
        hy = (VIEW_Y + center + (front[index][1] - center) * energy) * SCALE
        halo = (3.2 + 1.4 * level) * SCALE
        core = (1.6 + 0.7 * level) * SCALE
        draw.ellipse(
            (hx - halo, hy - halo, hx + halo, hy + halo),
            fill=_blend(SURFACE, ACCENT_LIGHT, 0.3),
        )
        draw.ellipse((hx - core, hy - core, hx + core, hy + core), fill=(*ACCENT_LIGHT, 255))

    def _draw_dots(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        size = 0.76 + 0.64 * level
        for cx, cy, radius, peak in dot_wave(elapsed, VIEW_W, VIEW_H):
            px = (VIEW_X + cx) * SCALE
            py = (VIEW_Y + cy) * SCALE
            r = radius * size * SCALE
            color = ACCENT_LIGHT if peak else ACCENT_MID
            draw.ellipse((px - r, py - r, px + r, py + r), fill=(*color, 255))

    def _draw_sonar(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        rail_y = (VIEW_Y + VIEW_H / 2) * SCALE
        draw.line(
            ((VIEW_X + 8) * SCALE, rail_y, (VIEW_X + VIEW_W - 8) * SCALE, rail_y),
            fill=DIVIDER,
            width=max(1, SCALE - 1),
        )
        amplitude = 0.55 + 0.45 * level
        for index in range(9):
            ex = VIEW_X + 8 + index * (VIEW_W - 16) / 8
            pulse = (0.5 + 0.5 * math.sin(elapsed * 2.8 - index * 0.75)) * amplitude
            radius = 1.0 + 1.5 * pulse
            color = _blend(SURFACE, ACCENT_MID, 0.14 + 0.72 * pulse)
            draw.ellipse(
                (
                    round((ex - radius) * SCALE),
                    round((VIEW_Y + VIEW_H / 2 - radius) * SCALE),
                    round((ex + radius) * SCALE),
                    round((VIEW_Y + VIEW_H / 2 + radius) * SCALE),
                ),
                fill=color,
            )
        ring_scale = 0.72 + 0.38 * level
        for cx, cy, radius, strength in sonar_rings(elapsed, VIEW_W, VIEW_H):
            radius *= ring_scale
            color = _blend(SURFACE, ACCENT_LIGHT, 0.14 + 0.86 * strength * amplitude)
            draw.ellipse(
                (
                    round((VIEW_X + cx - radius) * SCALE),
                    round((VIEW_Y + cy - radius) * SCALE),
                    round((VIEW_X + cx + radius) * SCALE),
                    round((VIEW_Y + cy + radius) * SCALE),
                ),
                outline=color,
                width=max(1, round(SCALE - 0.4 + 0.6 * level)),
            )
        core = 2.0 + 0.7 * math.sin(elapsed * 3.0) + 1.8 * level
        draw.ellipse(
            (
                round((VIEW_X + VIEW_W / 2 - core) * SCALE),
                round((VIEW_Y + VIEW_H / 2 - core) * SCALE),
                round((VIEW_X + VIEW_W / 2 + core) * SCALE),
                round((VIEW_Y + VIEW_H / 2 + core) * SCALE),
            ),
            fill=(*ACCENT_LIGHT, 255),
        )

    def _draw_orb(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        center_x = VIEW_X + VIEW_W / 2
        center_y = VIEW_Y + VIEW_H / 2
        pulse = 0.5 + 0.5 * math.sin(elapsed * 2.2)
        energy = 0.78 + 0.34 * level
        halo = (16.5 + 2.0 * pulse) * energy
        draw.ellipse(
            (
                round((center_x - halo) * SCALE),
                round((center_y - halo) * SCALE),
                round((center_x + halo) * SCALE),
                round((center_y + halo) * SCALE),
            ),
            outline=_blend(SURFACE, ACCENT_MID, 0.22 + 0.42 * pulse + 0.2 * level),
            width=max(1, round((1.3 + 0.4 * level) * SCALE)),
        )
        for radius, color in (
            ((14.0 + 1.7 * pulse) * energy, ACCENT),
            ((10.0 + 1.1 * pulse) * energy, ACCENT_MID),
            ((5.0 + 0.5 * pulse) * energy, ACCENT_LIGHT),
        ):
            draw.ellipse(
                (
                    round((center_x - radius) * SCALE),
                    round((center_y - radius) * SCALE),
                    round((center_x + radius) * SCALE),
                    round((center_y + radius) * SCALE),
                ),
                fill=(*color, 255),
            )
        spec = (2.4 + 0.6 * level) * energy
        draw.ellipse(
            (
                round((center_x - 4.2) * SCALE),
                round((center_y - 4.2) * SCALE),
                round((center_x - 4.2 + spec) * SCALE),
                round((center_y - 4.2 + spec) * SCALE),
            ),
            fill=(*WHITE, 255),
        )
        for cx, cy, radius in orb_particles(elapsed, VIEW_W, VIEW_H):
            px = center_x + (cx - VIEW_W / 2) * energy
            py = center_y + (cy - VIEW_H / 2) * energy
            r = radius * (0.8 + 0.45 * level)
            draw.ellipse(
                (
                    round((px - r) * SCALE),
                    round((py - r) * SCALE),
                    round((px + r) * SCALE),
                    round((py + r) * SCALE),
                ),
                fill=(*ACCENT_LIGHT, 255),
            )

    def _draw_border_comet(
        self,
        draw: ImageDraw.ImageDraw,
        width: int,
        height: int,
        radius: int,
        elapsed: float,
        level: float,
    ) -> None:
        segments = border_segments(elapsed, width - 2, height - 2, radius - 1)
        colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
        widths = (2.2, 2.4, 2.6)
        boost = 1.0 + 0.35 * level
        for points, color, line_width in zip(segments, colors, widths, strict=True):
            scaled = [((x + 1) * SCALE, (y + 1) * SCALE) for x, y in points]
            draw.line(
                scaled,
                fill=(*color, 255),
                width=round(line_width * boost * SCALE),
                joint="curve",
            )
