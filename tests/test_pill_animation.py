from __future__ import annotations

from orthogonal.pill_animation import (
    DOT_COLUMNS,
    DOT_ROWS,
    VIS_HEIGHT,
    VIS_WIDTH,
    border_segments,
    dot_wave,
    line_waves,
    rounded_rect_points,
)


def test_line_waves_have_three_layers_in_bounds() -> None:
    waves = line_waves(0.0)
    assert len(waves) == 3
    for wave in waves:
        assert len(wave) == 73
        assert wave[0][0] == 0.0
        assert wave[-1][0] == VIS_WIDTH
        assert all(0.0 < y < VIS_HEIGHT for _x, y in wave)
    assert line_waves(0.5) != waves


def test_dot_wave_is_dense_and_animated() -> None:
    dots = dot_wave(0.0)
    assert len(dots) == DOT_COLUMNS * DOT_ROWS
    assert len({round(cx, 3) for cx, _cy, _r, _peak in dots}) == DOT_COLUMNS
    assert len({round(cy, 3) for _cx, cy, _r, _peak in dots}) == DOT_ROWS
    for cx, cy, radius, _peak in dots:
        assert 0.0 < cx < VIS_WIDTH
        assert 0.0 < cy < VIS_HEIGHT
        assert 0.0 < radius < 6.0
    assert any(peak for *_rest, peak in dots)
    assert dot_wave(0.4) != dots


def test_border_segments_follow_rounded_perimeter() -> None:
    width, height, radius = 746.0, 274.0, 47.0
    path = rounded_rect_points(width, height, radius)
    assert all(0.0 <= x <= width and 0.0 <= y <= height for x, y in path)
    segments = border_segments(0.0, width, height, radius)
    assert len(segments) == 3
    for segment in segments:
        assert len(segment) >= 2
        assert all(0.0 <= x <= width and 0.0 <= y <= height for x, y in segment)
    assert border_segments(1.0, width, height, radius) != segments
