"""Entrypoint: `python -m orthogonal serve`."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

from orthogonal.config import default_config_path, load_settings
from orthogonal.notifier import WindowsToastNotifier
from orthogonal.rpc import JsonRpcPeer, StdioTransport
from orthogonal.server import OrthogonalServer
from orthogonal.standalone import build_standalone_server, run_standalone_server


def _configure_logging(level: str = "info") -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    try:
        path = default_config_path().with_name("orthogonal.log")
        path.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(path, maxBytes=1_000_000, backupCount=2, encoding="utf-8"))
    except OSError as err:
        sys.stderr.write(f"Orthogonal log file unavailable: {err}\n")
    logging.basicConfig(
        handlers=handlers,
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,
    )


async def serve_stdio() -> int:
    settings = load_settings()
    _configure_logging(settings.log_level)
    transport = StdioTransport()
    peer = JsonRpcPeer(transport)
    loop = asyncio.get_running_loop()
    holder: dict[str, OrthogonalServer] = {}

    def schedule(method: str) -> None:
        server = holder.get("server")
        if server is None:
            return
        coroutine = getattr(server.orchestrator, method)()
        try:
            asyncio.run_coroutine_threadsafe(coroutine, loop)
        except RuntimeError as err:
            coroutine.close()
            logging.getLogger(__name__).debug("Pill action %s skipped: %s", method, err)

    pill = None
    notifier = None
    if sys.platform == "win32":
        if os.environ.get("ORTHOGONAL_PILL", "1") != "0":
            from orthogonal.pill import build_pill

            pill = build_pill(
                settings.pill_animation,
                settings.hotkey,
                lambda: schedule("stop_listening"),
                lambda: schedule("cancel"),
            )
        if pill is None:
            notifier = WindowsToastNotifier()
    server = OrthogonalServer(peer, settings, notifier=notifier, pill=pill)
    holder["server"] = server
    run_task = asyncio.create_task(peer.run())
    stop_task = asyncio.create_task(server.stop_event.wait())
    try:
        await server.start()
        done, _pending = await asyncio.wait({run_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
        if stop_task in done:
            await peer.close()
            run_task.cancel()
            await asyncio.gather(run_task, return_exceptions=True)
        else:
            stop_task.cancel()
            await asyncio.gather(stop_task, return_exceptions=True)
    finally:
        await server.shutdown()
    return 0


async def serve_standalone() -> int:
    settings = load_settings()
    _configure_logging(settings.log_level)
    loop = asyncio.get_running_loop()
    holder: dict[str, OrthogonalServer] = {}

    def schedule(method: str) -> None:
        server = holder.get("server")
        if server is None:
            return
        coroutine = getattr(server.orchestrator, method)()
        try:
            asyncio.run_coroutine_threadsafe(coroutine, loop)
        except RuntimeError as err:
            coroutine.close()
            logging.getLogger(__name__).debug("Pill action %s skipped: %s", method, err)

    pill = None
    notifier = None
    if sys.platform == "win32":
        if os.environ.get("ORTHOGONAL_PILL", "1") != "0":
            from orthogonal.pill import build_pill

            pill = build_pill(
                settings.pill_animation,
                settings.hotkey,
                lambda: schedule("stop_listening"),
                lambda: schedule("cancel"),
            )
        if pill is None:
            notifier = WindowsToastNotifier()
    server = build_standalone_server(settings, notifier=notifier, pill=pill)
    holder["server"] = server
    return await run_standalone_server(server)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orthogonal", description="Orthogonal voice sidecar")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("standalone", help="Run standalone voice assistant (TinyASR + Bonsai, no OpenCode)")
    sub.add_parser("serve", help="Legacy JSON-RPC server over stdio (OpenCode tests only)")
    args = parser.parse_args(argv)
    if args.command in (None, "standalone"):
        try:
            return asyncio.run(serve_standalone())
        except KeyboardInterrupt:
            return 0
    if args.command == "serve":
        try:
            return asyncio.run(serve_stdio())
        except KeyboardInterrupt:
            return 0
    parser.print_help()
    return 2


def standalone_main() -> int:
    return main(["standalone"])


if __name__ == "__main__":
    exit_code = main()
    with contextlib.suppress(Exception):
        sys.stdout.flush()
        sys.stderr.flush()
    # Daemon stdin-reader thread may still block in readline on Windows;
    # bypass interpreter finalization to avoid a shutdown access violation.
    os._exit(exit_code)
