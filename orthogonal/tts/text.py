"""Text cleanup before speech synthesis."""

from __future__ import annotations

import re

_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE_RE = re.compile(r"`([^`]*)`")
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL_RE = re.compile(r"https?://\S+")
_MARKUP_RE = re.compile(r"[*_#>~|]+")
_SPACES_RE = re.compile(r"\s+")
_SENTENCE_RE = re.compile(r"[^.!?…]+[.!?…]+|[^.!?…]+$")


def clean_for_speech(text: str) -> str:
    value = str(text or "")
    value = _CODE_BLOCK_RE.sub(" ", value)
    value = _INLINE_CODE_RE.sub(r"\1", value)
    value = _IMAGE_RE.sub(" ", value)
    value = _LINK_RE.sub(r"\1", value)
    value = _URL_RE.sub(" ", value)
    value = _MARKUP_RE.sub(" ", value)
    value = _SPACES_RE.sub(" ", value)
    return value.strip()


def split_for_speech(text: str) -> list[str]:
    cleaned = clean_for_speech(text)
    if not cleaned:
        return []
    return [part.strip() for part in _SENTENCE_RE.findall(cleaned) if part.strip()]
