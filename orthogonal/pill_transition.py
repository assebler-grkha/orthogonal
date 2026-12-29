"""Morphing and crossfade frames for pill state transitions."""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageChops, ImageDraw

from orthogonal.pill_theme import MARGIN, SCALE, SURFACE

TRANSITION_SECONDS = 0.26


class PillTransitionMixin:
    def _transition_frame(
        self,
        target_pill: Image.Image,
        target_w: int,
        target_h: int,
        target_r: int,
        now: float,
        outline: Any,
    ) -> Image.Image:
        old_pill, old_w, old_h, old_r = self._transition_from  # type: ignore[misc]
        progress = min(1.0, max(0.0, (now - self._transition_start) / TRANSITION_SECONDS))
        ease = 1.0 - (1.0 - progress) ** 3
        old_raw = max(0.0, 1.0 - progress / 0.35)
        old_fade = old_raw * old_raw * (3.0 - 2.0 * old_raw)
        new_raw = max(0.0, min(1.0, (progress - 0.15) / 0.58))
        new_fade = new_raw * new_raw * (3.0 - 2.0 * new_raw)
        cur_w = max(1, round(old_w + (target_w - old_w) * ease))
        cur_h = max(1, round(old_h + (target_h - old_h) * ease))
        cur_r = max(1, round(old_r + (target_r - old_r) * ease))
        frame = self._shadow(cur_w, cur_h, cur_r, cache=False).copy()
        shell = self._shell(cur_w, cur_h, cur_r, outline)
        mask = self._rounded_mask(cur_w, cur_h, cur_r)
        old_layer = Image.new("RGBA", (cur_w, cur_h), (0, 0, 0, 0))
        old_layer.paste(old_pill, ((cur_w - old_w) // 2, 0))
        new_layer = Image.new("RGBA", (cur_w, cur_h), (0, 0, 0, 0))
        new_layer.paste(target_pill, ((cur_w - target_w) // 2, 0))
        self._fade_layer(old_layer, old_fade, mask)
        self._fade_layer(new_layer, new_fade, mask)
        pill_img = Image.alpha_composite(shell, old_layer)
        pill_img = Image.alpha_composite(pill_img, new_layer)
        frame.alpha_composite(pill_img, (MARGIN, MARGIN))
        return frame

    def _shell(
        self,
        width: int,
        height: int,
        radius: int,
        outline: Any,
    ) -> Image.Image:
        hi = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(hi)
        draw.rounded_rectangle(
            (0, 0, width * SCALE - 1, height * SCALE - 1),
            radius=radius * SCALE,
            fill=(*SURFACE, 255),
            outline=outline,
            width=max(2, round(1.2 * SCALE)),
        )
        return hi.resize((width, height), Image.Resampling.LANCZOS)

    def _rounded_mask(self, width: int, height: int, radius: int) -> Image.Image:
        mask_hi = Image.new("L", (width * SCALE, height * SCALE), 0)
        ImageDraw.Draw(mask_hi).rounded_rectangle(
            (0, 0, width * SCALE - 1, height * SCALE - 1),
            radius=radius * SCALE,
            fill=255,
        )
        return mask_hi.resize((width, height), Image.Resampling.LANCZOS)

    def _fade_layer(self, layer: Image.Image, factor: float, mask: Image.Image) -> None:
        if factor <= 0.0:
            layer.putalpha(Image.new("L", layer.size, 0))
            return
        alpha = ImageChops.multiply(layer.getchannel("A"), mask)
        if factor < 1.0:
            alpha = ImageChops.multiply(alpha, Image.new("L", layer.size, round(255 * factor)))
        layer.putalpha(alpha)
