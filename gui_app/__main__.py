"""CLI entry point for launching Game Jam Analyzer Studio (GUI + AI Scanner)."""

from __future__ import annotations

import argparse
import sys

import uvicorn

from .server import create_gui_app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Game Jam Analyzer Studio — GUI + AI/LLM Game Jam Scanner"
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host to bind GUI server.")
    parser.add_argument("--port", type=int, default=8080, help="Port for GUI server.")
    parser.add_argument(
        "--api-url",
        default="http://127.0.0.1:8000",
        help="External Game Jam Analyzer REST API URL.",
    )
    parser.add_argument(
        "--embedded",
        action="store_true",
        help="Run the unmodified src.api.app REST API in-process (no separate uvicorn needed).",
    )
    args = parser.parse_args()

    embedded_app = None
    if args.embedded:
        try:
            from src.api.app import app as upstream_app

            embedded_app = upstream_app
            print("[Studio] Embedded REST API enabled (src.api.app).")
        except Exception as exc:
            print(f"[Studio] Failed to load embedded src.api.app: {exc}", file=sys.stderr)
            sys.exit(1)

    app = create_gui_app(api_url=args.api_url, embedded_app=embedded_app)
    print(f"[Studio] Launching GUI at http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
