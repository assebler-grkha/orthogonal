"""Fixed-size compact pill layout and visualizer drawing."""

from __future__ import annotations

import math
from typing import Any

from PIL import ImageDraw

from orthogonal.pill_animation import (
    DOT_COLUMNS,
    DOT_ROWS,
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
    _blend,
)

VIEW_X = 12.0
VIEW_Y = 33.0
VIEW_W = 336.0
VIEW_H = 34.0
TEXT_X = 12.0
TEXT_Y = 71.0
BUTTON_Y = 94.0
BUTTON_H = 26.0
FINISH_X = 12.0
FINISH_W = 132.0
CANCEL_X = 152.0
CANCEL_W = 84.0


class PillViewsMixin:
    def _draw_fixed(
        self,
        draw: ImageDraw.ImageDraw,
        snapshot: dict[str, Any],
        phase: str,
        view: str,
        now: float,
        level: float,
    ) -> None:
        if view == "idle":
            self._draw_idle_compact(draw, now)
            return
        elapsed = max(0.0, now - self._listen_started) if view == "listening" else now
        self._draw_visualizer(draw, elapsed, level)
        chip_x = self._draw_header(draw, view, phase, elapsed)
        if view == "listening":
            self._draw_listening(draw, snapshot, chip_x)
        elif view == "answer":
            self._draw_answer(draw, snapshot, phase)
        elif view == "busy":
            body = str(snapshot.get("user_text") or "").strip() or "Обрабатываю запрос…"
            self._text(TEXT_X, TEXT_Y, self._fit(draw, body, "regular", 14, VIEW_W), "regular", 14, TEXT)
        else:
            self._text(TEXT_X, TEXT_Y + 1, "Готов слушать", "regular", 13, MUTED)

    def _draw_idle_compact(self, draw: ImageDraw.ImageDraw, now: float) -> None:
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
        self._hotkey_chip(draw, 252 - 10 - width, 10, width, 24)

    def _draw_header(self, draw: ImageDraw.ImageDraw, view: str, phase: str, elapsed: float) -> float:
        statuses = {
            "transcribing": "Распознаю…",
            "thinking": "Думаю…",
            "acting": "Выполняю…",
        }
        if view == "listening":
            status, color = "Слушаю…", ACCENT_LIGHT
        elif view == "busy":
            status, color = statuses.get(phase, "Думаю…"), MUTED
        elif view == "answer":
            if phase == "error":
                status, color = "Ошибка", MUTED
            elif phase == "speaking":
                status, color = "Озвучиваю…", GREEN
            else:
                status, color = "Ответ", MUTED
        else:
            status, color = "Готов", MUTED
        self._brand(draw, 12, 9, 22)
        self._text(40, 20, "Орто", "semibold", 13, TEXT, "lm")
        self._text(80, 20, status, "regular", 10, color, "lm")
        for column in range(2):
            for row in range(3):
                cx = 202 + column * 5
                cy = 14 + row * 6
                draw.ellipse(
                    (
                        round((cx - 1.1) * SCALE),
                        round((cy - 1.1) * SCALE),
                        round((cx + 1.1) * SCALE) - 1,
                        round((cy + 1.1) * SCALE) - 1,
                    ),
                    fill=(*FAINT, 255),
                )
        label = self._hotkey or "Хоткей выкл"
        style = "mono" if self._hotkey else "regular"
        chip_width = max(86.0, self._text_width(draw, label, style, 9) + 14)
        chip_x = 348 - chip_width
        self._hotkey_chip(draw, chip_x, 9, chip_width, 22)
        if view == "listening" and chip_x >= 240:
            timer = f"{int(elapsed // 60):02d}:{int(elapsed % 60):02d}"
            self._text(chip_x - 10, 20, timer, "mono", 9, MUTED, "rm")
        return chip_x

    def _draw_listening(self, draw: ImageDraw.ImageDraw, snapshot: dict[str, Any], chip_x: float) -> None:
        del chip_x
        transcript = str(snapshot.get("user_text") or "").strip()
        fallback = not transcript
        line = self._fit(draw, transcript or "Говорите — запись идёт…", "regular", 14, VIEW_W)
        self._text(TEXT_X, TEXT_Y, line, "regular", 14, MUTED if fallback else TEXT)
        self._rr(draw, FINISH_X, BUTTON_Y, FINISH_W, BUTTON_H, BUTTON_H / 2, fill=(*ACCENT, 255))
        self._rr(draw, 24, BUTTON_Y + 9, 8, 8, 2, fill=(*WHITE, 255))
        self._text(38, BUTTON_Y + BUTTON_H / 2, "Завершить запись", "semibold", 11, WHITE, "lm")
        self._rr(
            draw,
            CANCEL_X,
            BUTTON_Y,
            CANCEL_W,
            BUTTON_H,
            BUTTON_H / 2,
            fill=(*CANCEL, 255),
            outline=CANCEL_BORDER,
        )
        for x1, y1, x2, y2 in (
            (164, BUTTON_Y + 9, 172, BUTTON_Y + 17),
            (172, BUTTON_Y + 9, 164, BUTTON_Y + 17),
        ):
            draw.line(
                (round(x1 * SCALE), round(y1 * SCALE), round(x2 * SCALE), round(y2 * SCALE)),
                fill=(*TEXT, 255),
                width=max(1, round(1.5 * SCALE)),
            )
        self._text(178, BUTTON_Y + BUTTON_H / 2, "Отменить", "semibold", 11, TEXT, "lm")
        self._text(348, BUTTON_Y + BUTTON_H / 2, "ESC", "regular", 10, MUTED, "rm")
        self._buttons = {
            "finish": (
                MARGIN + FINISH_X,
                MARGIN + BUTTON_Y,
                MARGIN + FINISH_X + FINISH_W,
                MARGIN + BUTTON_Y + BUTTON_H,
            ),
            "cancel": (
                MARGIN + CANCEL_X,
                MARGIN + BUTTON_Y,
                MARGIN + CANCEL_X + CANCEL_W,
                MARGIN + BUTTON_Y + BUTTON_H,
            ),
        }

    def _draw_answer(self, draw: ImageDraw.ImageDraw, snapshot: dict[str, Any], phase: str) -> None:
        if phase == "error":
            reply_text = str(snapshot.get("error") or "").strip()
        else:
            speaking = phase == "speaking"
            partial = str(snapshot.get("partial") or "").strip()
            reply_text = partial if speaking and partial else str(snapshot.get("reply_text") or "").strip()
        lines = self._wrap(draw, reply_text or "…", "semibold", 14, VIEW_W, 2)
        for index, line in enumerate(lines):
            self._text(TEXT_X, 70 + index * 18, line, "semibold", 14, TEXT)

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
        base_colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
        energy = 0.28 + 0.72 * level
        brightness = 0.32 + 0.68 * level
        colors = tuple(_blend(SURFACE, color, brightness) for color in base_colors)
        widths = (1.6, 1.8, 2.2)
        center = VIEW_H / 2
        waves = line_waves(elapsed, VIEW_W, VIEW_H)
        for points, color, line_width in zip(waves, colors, widths, strict=True):
            scaled = [
                ((VIEW_X + x) * SCALE, (VIEW_Y + center + (y - center) * energy) * SCALE) for x, y in points
            ]
            draw.line(
                scaled,
                fill=color,
                width=max(1, round((line_width * (0.65 + 0.45 * level)) * SCALE)),
                joint="curve",
            )
        front = waves[-1]
        speed = 70.0 + 150.0 * level
        index = round(((elapsed * speed) % VIEW_W) / VIEW_W * (len(front) - 1))
        hx = (VIEW_X + front[index][0]) * SCALE
        hy = (VIEW_Y + center + (front[index][1] - center) * energy) * SCALE
        halo = (2.0 + 2.0 * level) * SCALE
        core = (1.0 + 1.0 * level) * SCALE
        draw.ellipse(
            (hx - halo, hy - halo, hx + halo, hy + halo),
            fill=_blend(SURFACE, ACCENT_LIGHT, 0.2 + 0.45 * level),
        )
        draw.ellipse(
            (hx - core, hy - core, hx + core, hy + core),
            fill=(*_blend(SURFACE, ACCENT_LIGHT, 0.45 + 0.55 * level)[:3], 255),
        )

    def _draw_dots(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        base_color = _blend(SURFACE, ACCENT_MID, 0.45 + 0.55 * level)
        for index, (cx, cy, radius, peak) in enumerate(dot_wave(elapsed, VIEW_W, VIEW_H, level=level)):
            column, row = index % DOT_COLUMNS, index // DOT_COLUMNS
            dx = min(column, DOT_COLUMNS - 1 - column)
            dy = min(row, DOT_ROWS - 1 - row)
            if (dy == 0 and dx < 3) or (dy == 1 and dx < 2) or (dy == 2 and dx < 1):
                continue
            px = (VIEW_X + cx) * SCALE
            py = (VIEW_Y + cy) * SCALE
            r = max(0.8, radius) * SCALE
            color = ACCENT_LIGHT if peak else base_color[:3]
            draw.ellipse((px - r, py - r, px + r, py + r), fill=(*color, 255))

    def _draw_sonar(self, draw: ImageDraw.ImageDraw, elapsed: float, level: float) -> None:
        rail_y = (VIEW_Y + VIEW_H / 2) * SCALE
        draw.line(
            ((VIEW_X + 6) * SCALE, rail_y, (VIEW_X + VIEW_W - 6) * SCALE, rail_y),
            fill=DIVIDER,
            width=max(1, SCALE - 1),
        )
        amplitude = 0.25 + 0.75 * level
        for index in range(9):
            ex = VIEW_X + 8 + index * (VIEW_W - 16) / 8
            pulse = (0.5 + 0.5 * math.sin(elapsed * 2.8 - index * 0.75)) * amplitude
            radius = 1.0 + 1.3 * pulse
            color = _blend(SURFACE, ACCENT_MID, 0.10 + 0.78 * pulse)
            draw.ellipse(
                (
                    round((ex - radius) * SCALE),
                    round((VIEW_Y + VIEW_H / 2 - radius) * SCALE),
                    round((ex + radius) * SCALE),
                    round((VIEW_Y + VIEW_H / 2 + radius) * SCALE),
                ),
                fill=color,
            )
        ring_scale = 0.45 + 0.55 * level
        for cx, cy, radius, strength in sonar_rings(elapsed, VIEW_W, VIEW_H):
            radius *= ring_scale
            color = _blend(SURFACE, ACCENT_LIGHT, 0.10 + 0.88 * strength * amplitude)
            draw.ellipse(
                (
                    round((VIEW_X + cx - radius) * SCALE),
                    round((VIEW_Y + cy - radius) * SCALE),
                    round((VIEW_X + cx + radius) * SCALE),
                    round((VIEW_Y + cy + radius) * SCALE),
                ),
                outline=color,
                width=max(1, round(1.0 + 0.8 * level + 0.4)),
            )
        core = 1.4 + 0.4 * math.sin(elapsed * 3.0) + 1.8 * level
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
        fit = min(1.0, VIEW_H / 40.0)
        pulse = 0.5 + 0.5 * math.sin(elapsed * 2.2)
        energy = (0.42 + 0.58 * level) * fit
        halo = (16.5 + 2.0 * pulse) * energy
        draw.ellipse(
            (
                round((center_x - halo) * SCALE),
                round((center_y - halo) * SCALE),
                round((center_x + halo) * SCALE),
                round((center_y + halo) * SCALE),
            ),
            outline=_blend(SURFACE, ACCENT_MID, 0.12 + 0.25 * level + 0.4 * pulse * level),
            width=max(1, round(1.0 + 0.7 * level)),
        )
        body_brightness = 0.35 + 0.65 * level
        for radius, color in (
            ((14.0 + 1.7 * pulse) * energy, _blend(SURFACE, ACCENT, body_brightness)[:3]),
            ((10.0 + 1.1 * pulse) * energy, _blend(SURFACE, ACCENT_MID, body_brightness)[:3]),
            ((5.0 + 0.5 * pulse) * energy, _blend(SURFACE, ACCENT_LIGHT, 0.45 + 0.55 * level)[:3]),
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
        spec = (1.8 + 1.2 * level) * energy
        draw.ellipse(
            (
                round((center_x - 4.2 * fit) * SCALE),
                round((center_y - 4.2 * fit) * SCALE),
                round((center_x - 4.2 * fit + spec) * SCALE),
                round((center_y - 4.2 * fit + spec) * SCALE),
            ),
            fill=(*WHITE, 255),
        )
        for cx, cy, radius in orb_particles(elapsed, VIEW_W, VIEW_H):
            px = center_x + (cx - VIEW_W / 2) * energy
            py = center_y + (cy - VIEW_H / 2) * energy
            r = radius * (0.35 + 0.65 * level) * fit
            draw.ellipse(
                (
                    round((px - r) * SCALE),
                    round((py - r) * SCALE),
                    round((px + r) * SCALE),
                    round((py + r) * SCALE),
                ),
                fill=(*_blend(SURFACE, ACCENT_LIGHT, 0.35 + 0.65 * level)[:3], 255),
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
        length_scale = 0.35 + 0.65 * level
        segments = border_segments(elapsed, width - 2, height - 2, radius - 1, length_scale=length_scale)
        base_colors = (ACCENT, ACCENT_MID, ACCENT_LIGHT)
        brightness = 0.3 + 0.7 * level
        colors = tuple(_blend(SURFACE, color, brightness) for color in base_colors)
        widths = (2.2, 2.4, 2.6)
        thickness = 0.55 + 0.55 * level
        for points, color, line_width in zip(segments, colors, widths, strict=True):
            scaled = [((x + 1) * SCALE, (y + 1) * SCALE) for x, y in points]
            draw.line(
                scaled,
                fill=color,
                width=max(1, round(line_width * thickness * SCALE)),
                joint="curve",
            )
