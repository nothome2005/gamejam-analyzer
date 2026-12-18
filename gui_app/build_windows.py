"""Build a standalone Windows executable + portable ZIP for Game Jam Analyzer Studio."""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "GameJamAnalyzerStudio"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"
ICO_PATH = ROOT / "gui_app" / "static" / "app.ico"
PORTABLE_ZIP = DIST_DIR / f"{APP_NAME}-win64-portable.zip"


def build() -> None:
    # Ensure previous outputs are clean
    for p in (DIST_DIR / APP_NAME, BUILD_DIR / APP_NAME):
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    if PORTABLE_ZIP.exists():
        PORTABLE_ZIP.unlink()

    add_static = f"{ROOT / 'gui_app' / 'static'};gui_app/static"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        APP_NAME,
        "--icon",
        str(ICO_PATH),
        "--add-data",
        add_static,
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "src.api.app",
        "--collect-submodules",
        "src",
        "--collect-submodules",
        "gui_app",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR),
        "--specpath",
        str(BUILD_DIR),
        str(ROOT / "gui_app" / "desktop.py"),
    ]
    print("[Build] Running PyInstaller:", " ".join(cmd))
    subprocess.run(cmd, check=True, cwd=str(ROOT))

    exe_path = DIST_DIR / f"{APP_NAME}.exe"
    if not exe_path.exists():
        raise RuntimeError(f"Expected EXE not found at {exe_path}")

    readme_txt = (
        "Game Jam Analyzer Studio (Standalone Windows Edition)\n"
        "=====================================================\n\n"
        "How to run:\n"
        "  1. Double-click GameJamAnalyzerStudio.exe\n"
        "  2. The app launches an embedded Game Jam Analyzer REST API (OpenAPI 3.0.3)\n"
        "     and opens the itch.io-styled GUI in its own desktop window.\n"
        "  3. Close the console window (or press Ctrl+C) to stop the app.\n\n"
        "Optional LLM Setup:\n"
        "  - Built-in Heuristic Parser works offline with zero API keys.\n"
        "  - For Google Gemini (gemini-4-hydrogen): set GEMINI_API_KEY env var or paste\n"
        "    it inside the app's Settings dialog (kept in browser memory only).\n"
        "  - For local LLMs (Ollama / LM Studio / llama.cpp / Basalt):\n"
        "    open Settings -> click a preset -> Test & Load Models -> Save.\n"
        "    See LOCAL_LLM_GUIDE.md for exact launch commands and tips.\n\n"
        "Scan history is stored locally in %APPDATA%\\GameJamAnalyzer\\scanner_history.db\n"
    )
    readme_file = DIST_DIR / "README_WINDOWS.txt"
    readme_file.write_text(readme_txt, encoding="utf-8")

    guide_file = ROOT / "gui_app" / "LOCAL_LLM_GUIDE.md"
    with zipfile.ZipFile(
        PORTABLE_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
    ) as zf:
        zf.write(exe_path, arcname=f"{APP_NAME}.exe")
        zf.write(readme_file, arcname="README_WINDOWS.txt")
        if guide_file.exists():
            zf.write(guide_file, arcname="LOCAL_LLM_GUIDE.md")

    print(f"[Build] EXE size: {exe_path.stat().st_size / (1024 * 1024):.1f} MB -> {exe_path}")
    print(
        f"[Build] ZIP size: {PORTABLE_ZIP.stat().st_size / (1024 * 1024):.1f} MB -> {PORTABLE_ZIP}"
    )


if __name__ == "__main__":
    build()
