"""Pure geometry for the three selectable pill animations."""

from __future__ import annotations

import math
from collections.abc import Sequence

Point = tuple[float, float]

VIS_WIDTH = 700.0
VIS_HEIGHT = 54.0
DOT_COLUMNS = 55
DOT_ROWS = 5
LINE_CYCLES = 2.4
DOT_PERIOD = 1.45
BORDER_PERIOD = 3.0
SONAR_PERIOD = 1.6

_LINE_SPECS = ((15.0, 0.4, 2.0), (11.0, 1.3, 1.75), (7.0, 2.2, 1.55))
_DOT_BASE = (0.9, 1.2, 1.5, 1.2, 0.9)
_DOT_AMP = (1.3, 2.0, 2.7, 2.0, 1.3)
_BORDER_LENGTHS = (96.0, 52.0, 40.0)


def line_waves(
    t: float,
    width: float = VIS_WIDTH,
    height: float = VIS_HEIGHT,
    samples: int = 72,
) -> list[list[Point]]:
    """Return three layered sine waves for the 'line' animation."""
    center = height / 2
    scale = height / VIS_HEIGHT
    waves: list[list[Point]] = []
    for amplitude, offset, period in _LINE_SPECS:
        points: list[Point] = []
        for index in range(samples + 1):
            x = width * index / samples
            angle = 2 * math.pi * (LINE_CYCLES * x / width - t / period) + offset
            points.append((x, center + amplitude * scale * math.sin(angle)))
        waves.append(points)
    return waves


def dot_wave(
    t: float,
    width: float = VIS_WIDTH,
    height: float = VIS_HEIGHT,
    columns: int = DOT_COLUMNS,
    rows: int = DOT_ROWS,
    level: float = 1.0,
) -> list[tuple[float, float, float, bool]]:
    """Return (cx, cy, radius, is_peak) for the voice-reactive dot wave."""
    margin_x = 8.0
    spacing_x = (width - 2 * margin_x) / max(1, columns - 1)
    margin_y = 8.0
    spacing_y = (height - 2 * margin_y) / max(1, rows - 1)
    base = [_row_value(_DOT_BASE, row, rows) for row in range(rows)]
    amp = [_row_value(_DOT_AMP, row, rows) for row in range(rows)]
    loudness = max(0.0, min(1.0, level))
    energy = 0.28 + 0.72 * loudness
    dots: list[tuple[float, float, float, bool]] = []
    for row in range(rows):
        cy = margin_y + row * spacing_y
        row_shift = 0.75 * (row - (rows - 1) / 2)
        for col in range(columns):
            cx = margin_x + col * spacing_x
            phase = 2 * math.pi * (2.2 * col / max(1, columns - 1) - t / DOT_PERIOD) + row_shift
            raw_crest = (0.5 + 0.5 * math.sin(phase)) ** 2
            radius = base[row] * 0.75 + amp[row] * raw_crest * energy
            peak = raw_crest > 0.55 and loudness > 0.12
            dots.append((cx, cy, radius, peak))
    return dots


def sonar_rings(
    t: float,
    width: float = VIS_WIDTH,
    height: float = VIS_HEIGHT,
    count: int = 3,
) -> list[tuple[float, float, float, float]]:
    """Return (cx, cy, radius, strength) for expanding rings; strength fades out."""
    cx, cy = width / 2, height / 2
    rings: list[tuple[float, float, float, float]] = []
    for index in range(max(1, count)):
        progress = (t / SONAR_PERIOD + index / count) % 1.0
        radius = 4.0 + progress * min(22.0, height / 2 - 2.0)
        strength = (1.0 - progress) ** 1.4
        rings.append((cx, cy, radius, strength))
    return rings


def orb_particles(
    t: float,
    width: float = VIS_WIDTH,
    height: float = VIS_HEIGHT,
    count: int = 5,
) -> list[tuple[float, float, float]]:
    """Return (cx, cy, radius) for particles orbiting the orb."""
    center_x, center_y = width / 2, height / 2
    particles: list[tuple[float, float, float]] = []
    for index in range(max(1, count)):
        angle = t * 1.5 + index * 2 * math.pi / count
        spread = min(16.0, height / 2 - 3.0)
        orbit_x = spread + 2.0 * math.sin(t * 0.9 + index * 1.7)
        orbit_y = spread * 0.5
        radius = 1.4 + 0.6 * math.sin(t * 2.4 + index)
        particles.append(
            (
                center_x + orbit_x * math.cos(angle),
                center_y + orbit_y * math.sin(angle),
                radius,
            )
        )
    return particles


def rounded_rect_points(
    width: float,
    height: float,
    radius: float,
    corner_steps: int = 12,
) -> list[Point]:
    """Return a clockwise closed perimeter of a rounded rectangle (no duplicate end)."""
    r = min(radius, width / 2, height / 2)
    points: list[Point] = [(r, 0.0), (width - r, 0.0)]
    _append_arc(points, (width - r, r), r, -90.0, corner_steps)
    points.append((width, height - r))
    _append_arc(points, (width - r, height - r), r, 0.0, corner_steps)
    points.append((r, height))
    _append_arc(points, (r, height - r), r, 90.0, corner_steps)
    points.append((0.0, r))
    _append_arc(points, (r, r), r, 180.0, corner_steps)
    return points


def border_segments(
    t: float,
    width: float,
    height: float,
    radius: float,
    period: float = BORDER_PERIOD,
    length_scale: float = 1.0,
) -> list[list[Point]]:
    """Return tail, mid and head polylines of the comet travelling along the border."""
    path = rounded_rect_points(width, height, radius)
    cumulative = _cumulative(path)
    total = cumulative[-1]
    start = (t / period * total) % total
    segments: list[list[Point]] = []
    cursor = start
    for length in _BORDER_LENGTHS:
        segments.append(_slice_path(path, cumulative, total, cursor, length * length_scale))
        cursor += length * length_scale
    return segments


def _row_value(values: Sequence[float], row: int, rows: int) -> float:
    if rows == len(values):
        return values[row]
    position = row * (len(values) - 1) / max(1, rows - 1)
    low = int(math.floor(position))
    high = min(len(values) - 1, low + 1)
    blend = position - low
    return values[low] * (1 - blend) + values[high] * blend


def _append_arc(
    points: list[Point],
    center: Point,
    radius: float,
    start_deg: float,
    steps: int,
) -> None:
    for step in range(1, steps + 1):
        angle = math.radians(start_deg + 90.0 * step / steps)
        points.append((center[0] + radius * math.cos(angle), center[1] + radius * math.sin(angle)))


def _cumulative(path: Sequence[Point]) -> list[float]:
    result = [0.0]
    for index, point in enumerate(path):
        nxt = path[(index + 1) % len(path)]
        result.append(result[-1] + math.dist(point, nxt))
    return result


def _point_at(
    path: Sequence[Point],
    cumulative: Sequence[float],
    total: float,
    distance: float,
) -> Point:
    d = distance % total
    for index, start in enumerate(path):
        if cumulative[index + 1] >= d:
            end = path[(index + 1) % len(path)]
            span = cumulative[index + 1] - cumulative[index]
            blend = 0.0 if span <= 0 else (d - cumulative[index]) / span
            return (start[0] + (end[0] - start[0]) * blend, start[1] + (end[1] - start[1]) * blend)
    return path[0]


def _slice_path(
    path: Sequence[Point],
    cumulative: Sequence[float],
    total: float,
    start: float,
    length: float,
) -> list[Point]:
    samples = max(2, int(math.ceil(length / 5.0)) + 1)
    return [_point_at(path, cumulative, total, start + length * i / (samples - 1)) for i in range(samples)]
