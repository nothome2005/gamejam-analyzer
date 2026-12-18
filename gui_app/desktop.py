"""Standalone desktop launcher for Game Jam Analyzer (itch.io-style Windows EXE).

Starts the embedded FastAPI backend + itch.io-styled Web GUI on a free local port
and opens it in a clean native app window (Edge/Chrome ``--app`` mode, or default browser).
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from gui_app.server import create_gui_app


def _find_free_port(preferred: int = 8080) -> int:
    for port in (preferred, 8081, 8082, 8090, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return 8080


def _default_db_path() -> Path:
    appdata = os.getenv("APPDATA")
    if appdata:
        return Path(appdata) / "GameJamAnalyzer" / "scanner_history.db"
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "data" / "scanner_history.db"
    return Path(__file__).resolve().parent / "data" / "scanner_history.db"


def _find_app_browser() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    for name in ("msedge", "chrome", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def _open_window(url: str) -> None:
    time.sleep(0.9)
    browser = _find_app_browser()
    if browser:
        try:
            subprocess.Popen(
                [browser, f"--app={url}", "--window-size=1360,860"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            pass
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser(description="GameJam.io — Standalone Desktop Launcher")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--api-url", default="http://127.0.0.1:8000")
    parser.add_argument(
        "--external-api",
        action="store_true",
        help="Connect to an external REST API instead of embedded src.api.app.",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Run server headless without opening a desktop window.",
    )
    args = parser.parse_args()

    embedded_app = None
    if not args.external_api:
        from src.api.app import app as upstream_app

        embedded_app = upstream_app

    port = _find_free_port(args.port)
    url = f"http://{args.host}:{port}"
    db_path = _default_db_path()
    app = create_gui_app(api_url=args.api_url, embedded_app=embedded_app, db_path=db_path)

    if not args.no_browser:
        threading.Thread(target=_open_window, args=(url,), daemon=True).start()

    # Keep stdout safe when frozen with --noconsole (PyInstaller sets stdout/stderr to None)
    config = uvicorn.Config(
        app,
        host=args.host,
        port=port,
        log_level="warning" if getattr(sys, "frozen", False) else "info",
        log_config=None if sys.stdout is None else uvicorn.config.LOGGING_CONFIG,
    )
    server = uvicorn.Server(config)
    print(f"[GameJam.io] Standalone Studio running at {url} (DB: {db_path})", flush=True)
    server.run()


if __name__ == "__main__":
    main()
