"""Lifecycle management for the local Ternary Bonsai 2B llama-server."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from orthogonal.config import default_config_path

log = logging.getLogger(__name__)


class BonsaiServer:
    """Start a local llama-server for Bonsai and expose it as an OpenAI-compatible provider."""

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 8099,
        model_dir: Path | None = None,
        runtime_dir: Path | None = None,
    ) -> None:
        self.host = host
        self.port = port
        self.model_dir = model_dir or default_config_path().parent / "models" / "ternary-bonsai-2-2b"
        self._runtime_dir = runtime_dir
        self._process: subprocess.Popen[bytes] | None = None
        self._log_file: Any = None
        self._log_path = default_config_path().parent / "bonsai.log"

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    def provider(self) -> dict[str, str]:
        return {
            "id": "bonsai",
            "name": "Ternary Bonsai 2B",
            "base_url": self.base_url,
            "api_key": "",
            "model": "ternary-bonsai-2-2b",
        }

    def _health_ok(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://{self.host}:{self.port}/health", timeout=1.0) as response:
                return int(getattr(response, "status", 200)) == 200
        except (OSError, urllib.error.URLError, TimeoutError, ValueError):
            return False

    def _find_runtime(self) -> tuple[Path, Path | None]:
        if self._runtime_dir is not None:
            runtime = self._runtime_dir
            prism = runtime / "prism"
            return runtime, prism if prism.is_dir() else None
        backends = Path.home() / ".lmstudio" / "extensions" / "backends"
        if not backends.is_dir():
            raise RuntimeError("Не найдено окружение llama.cpp (LM Studio)")
        runtimes = sorted(
            (
                path
                for path in backends.iterdir()
                if path.is_dir()
                and "llama.cpp" in path.name
                and "prism" not in path.name
                and "cuda13" in path.name
                and (path / "llama-server.exe").exists()
            ),
            key=lambda path: path.name,
            reverse=True,
        )
        if not runtimes:
            raise RuntimeError("Не найден llama-server.exe с поддержкой CUDA")
        prism_dirs = sorted(
            (
                path / "prism"
                for path in backends.iterdir()
                if path.is_dir() and "prism" in path.name and (path / "prism").is_dir()
            ),
            key=lambda path: path.parent.name,
            reverse=True,
        )
        return runtimes[0], prism_dirs[0] if prism_dirs else None

    def _log_tail(self) -> str:
        try:
            return self._log_path.read_text(encoding="utf-8", errors="replace")[-800:]
        except OSError:
            return ""

    def _wait_ready(self, timeout: float = 90.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            proc = self._process
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(
                    f"Bonsai llama-server завершился с кодом {proc.returncode}: {self._log_tail()}"
                )
            if self._health_ok():
                return
            time.sleep(0.25)
        raise RuntimeError("Bonsai llama-server не запустился вовремя")

    def ensure_running(self) -> None:
        if self._health_ok():
            return
        if self._process is not None and self._process.poll() is None:
            self._wait_ready()
            return
        model = self.model_dir / "Ternary-Bonsai-2-2B-Q2_0.gguf"
        mmproj = self.model_dir / "Ternary-Bonsai-2-2B-mmproj-Q8_0.gguf"
        if not model.exists() or not mmproj.exists():
            raise RuntimeError(f"Модель Bonsai не найдена в {self.model_dir}")
        runtime, prism = self._find_runtime()
        env = os.environ.copy()
        if prism is not None:
            env["PATH"] = str(prism) + os.pathsep + env.get("PATH", "")
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_file = open(self._log_path, "ab")  # noqa: SIM115 - closed in stop()
        args = [
            str(runtime / "llama-server.exe"),
            "-m",
            str(model),
            "--mmproj",
            str(mmproj),
            "-ngl",
            "99",
            "-fa",
            "on",
            "-c",
            "32768",
            "--host",
            self.host,
            "--port",
            str(self.port),
            "--alias",
            "ternary-bonsai-2-2b",
        ]
        flags = 0
        if sys.platform == "win32":
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(
                subprocess, "CREATE_NEW_PROCESS_GROUP", 0
            )
        self._process = subprocess.Popen(
            args,
            cwd=str(runtime),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._log_file,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        log.info("Bonsai llama-server started (pid %s, port %s)", self._process.pid, self.port)
        self._wait_ready()

    def stop(self) -> None:
        proc = self._process
        self._process = None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        if self._log_file is not None:
            self._log_file.close()
            self._log_file = None


__all__ = ["BonsaiServer"]
