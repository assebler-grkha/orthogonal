"""Best-effort spoken progress phrases while a slow model turn runs."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from typing import Any

from orthogonal.providers import (
    build_progress_messages,
    chat_completion,
    clean_progress_phrase,
    find_provider,
    progress_prompt,
)
from orthogonal.state import Phase

log = logging.getLogger(__name__)


@dataclass(slots=True)
class ProgressContext:
    settings: Any
    bridge: Any
    state: Any
    tts: Any
    emit: Any
    restore_phase: Any


async def _generate(text: str, ctx: ProgressContext) -> str:
    settings = ctx.settings
    provider = (
        find_provider(settings.providers, settings.active_provider)
        if settings.active_provider != "opencode"
        else None
    )
    try:
        if provider is not None:
            raw = await chat_completion(provider, build_progress_messages(text), timeout=15.0, max_tokens=48)
        else:
            raw = await ctx.bridge.fast_answer(progress_prompt(text), [])
    except Exception as err:  # noqa: BLE001 - progress is best-effort
        log.debug("Progress phrase failed: %s", err)
        return ""
    return clean_progress_phrase(raw)


async def _speak(phrase: str, turn: int, ctx: ProgressContext) -> None:
    if ctx.state.turn_id != turn:
        return
    log.info("Progress phrase: %s", phrase)
    ctx.state.partial = phrase
    ctx.state.set_phase(Phase.SPEAKING)
    await ctx.emit()
    try:
        await ctx.tts.speak(phrase)
    except Exception as err:  # noqa: BLE001 - TTS failure must not break the main job
        log.warning("Progress TTS failed: %s", err)
    if ctx.state.turn_id == turn:
        ctx.state.set_phase(ctx.restore_phase)
        await ctx.emit()


async def await_with_progress(
    work: asyncio.Task[str],
    text: str,
    turn: int,
    ctx: ProgressContext,
) -> str:
    if not ctx.settings.speak:
        return await work
    progress = asyncio.create_task(_generate(text, ctx))
    try:
        done, _pending = await asyncio.wait({work, progress}, return_when=asyncio.FIRST_COMPLETED)
        if progress in done:
            try:
                phrase = progress.result()
            except Exception as err:  # noqa: BLE001 - failure must not break the main job
                log.debug("Progress task failed: %s", err)
                phrase = ""
            if phrase and not work.done() and ctx.state.turn_id == turn:
                await asyncio.wait({work}, timeout=0.5)
                if not work.done():
                    await _speak(phrase, turn, ctx)
        return await work
    finally:
        if not progress.done():
            progress.cancel()
        with contextlib.suppress(asyncio.CancelledError, Exception):
            await progress


__all__ = ["ProgressContext", "await_with_progress"]
