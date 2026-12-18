"""FastAPI BFF server powering the Game Jam Analyzer Studio GUI and AI/LLM Scanner."""

from __future__ import annotations

import csv
import io
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI, Header, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .api_client import GameJamAPIClient
from .llm_parser import parse_jam_page, parse_project_page, probe_llm_server
from .schemas import (
    LOCAL_LLM_PRESETS,
    VALID_GENRES,
    BatchScanRequest,
    ImportJamRequest,
    LLMProbeRequest,
    ParsedJamResult,
    ParsedProjectResult,
    ProjectScanRequest,
    ScanRequest,
)
from .scraper import (
    ScrapedPage,
    UnsafeURLError,
    fetch_jam_page,
    fetch_jam_with_subpages,
    parse_html_content,
)
from .storage import ScanHistoryStore


def _resolve_static_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "gui_app" / "static"
    return Path(__file__).resolve().parent / "static"


STATIC_DIR = _resolve_static_dir()


def create_gui_app(
    *,
    api_url: str = "http://127.0.0.1:8000",
    embedded_app: Any | None = None,
    db_path: Path | None = None,
    allow_private_urls: bool = False,
) -> FastAPI:
    """Create and configure the standalone Studio GUI + AI Scanner FastAPI app."""
    app = FastAPI(
        title="Game Jam Analyzer Studio (GUI + AI Scanner)",
        description="Standalone GUI client extending Game Jam Analyzer REST API with LLM URL scanning.",
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    api_client = GameJamAPIClient(base_url=api_url, embedded_app=embedded_app)
    store = ScanHistoryStore(db_path=db_path)
    activity_log: list[dict[str, Any]] = []

    # Expose state for tests and CLI diagnostics
    app.state.api_client = api_client
    app.state.store = store
    app.state.activity_log = activity_log
    app.state.allow_private_urls = allow_private_urls

    def record_activity(
        method: str, path: str, status_code: int, role: str, latency_ms: float
    ) -> None:
        activity_log.insert(
            0,
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "method": method,
                "path": path,
                "status_code": status_code,
                "role": role,
                "latency_ms": latency_ms,
            },
        )
        del activity_log[120:]

    async def proxy(
        method: str,
        path: str,
        role: str,
        *,
        params: dict[str, Any] | None = None,
        body: dict[str, Any] | None = None,
    ) -> JSONResponse:
        try:
            code, payload, ms = await api_client.request(
                method, path, role=role, params=params, json_body=body
            )
            record_activity(method, path, code, role, ms)
            return JSONResponse(
                status_code=code, content=payload, headers={"X-Upstream-Latency-Ms": str(ms)}
            )
        except httpx.HTTPError as exc:
            record_activity(method, path, 502, role, 0.0)
            return JSONResponse(
                status_code=502,
                content={
                    "title": "Upstream API Unreachable",
                    "status": 502,
                    "detail": (
                        f"Не вдалося підключитися до REST API ({api_client.base_url}). "
                        f"Увімкніть Embedded Mode або запустіть сервер на порту 8000. Деталі: {exc}"
                    ),
                },
            )

    # ── Status & Settings ─────────────────────────────────────────────
    @app.get("/api/gui/status")
    async def gui_status():
        upstream_ok = False
        upstream_info: Any = None
        try:
            code, payload, ms = await api_client.request("GET", "/health", role="Guest")
            upstream_ok = code == 200
            upstream_info = {"status_code": code, "latency_ms": ms, "body": payload}
        except Exception as exc:
            upstream_info = {"error": str(exc)}

        return {
            "studio_version": "1.0.0",
            "api_mode": "embedded" if api_client.use_embedded else "external",
            "embedded_available": api_client.embedded_app is not None,
            "api_url": api_client.base_url,
            "upstream_ok": upstream_ok,
            "upstream": upstream_info,
            "valid_genres": list(VALID_GENRES),
            "env_keys": {
                "gemini_api_key_set": bool(os.getenv("GEMINI_API_KEY")),
                "openai_api_key_set": bool(os.getenv("OPENAI_API_KEY")),
            },
            "scans_count": len(store.list_scans(limit=500)),
        }

    @app.post("/api/gui/settings/connection")
    async def update_connection(request: Request):
        body = await request.json()
        api_client.configure(
            base_url=body.get("api_url"),
            use_embedded=body.get("use_embedded"),
        )
        return await gui_status()

    @app.get("/api/gui/activity")
    async def get_activity():
        return activity_log

    # ── Local / Cloud LLM Presets & Probe ─────────────────────────────
    @app.get("/api/gui/llm/presets")
    async def get_llm_presets():
        return LOCAL_LLM_PRESETS

    @app.post("/api/gui/llm/probe")
    async def probe_llm(req: LLMProbeRequest):
        return await probe_llm_server(req)

    # ── AI / LLM Game Jam URL Scanner ─────────────────────────────────
    @app.post("/api/gui/scan", response_model=ParsedJamResult)
    async def scan_jam(req: ScanRequest):
        if not req.url and not req.raw_text:
            return JSONResponse(
                status_code=422,
                content={
                    "detail": "Вкажіть URL сторінки джему або вставте текст/HTML для аналізу."
                },
            )

        try:
            if req.url and req.url.strip():
                page = await fetch_jam_with_subpages(
                    req.url.strip(),
                    follow_subpages=req.follow_subpages and req.llm.follow_subpages,
                    allow_private=app.state.allow_private_urls,
                )
            else:
                raw = req.raw_text or ""
                if "<html" in raw.lower() or "<div" in raw.lower() or "<p>" in raw.lower():
                    page = parse_html_content(raw, url="pasted://html")
                else:
                    first_line = raw.strip().splitlines()[0][:100] if raw.strip() else "Pasted Jam"
                    page = ScrapedPage(url="pasted://text", title=first_line, text=raw[:25000])
        except UnsafeURLError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except httpx.HTTPError as exc:
            return JSONResponse(
                status_code=502,
                content={
                    "detail": (
                        f"Не вдалося завантажити сторінку ({exc}). "
                        "Ви можете скопіювати текст сторінки та вставити його у вкладку 'Paste HTML / Text'."
                    )
                },
            )

        result = await parse_jam_page(page, req.llm)
        store.save_scan(result)
        record_activity("SCAN", result.source_url, 200, result.provider_used, 0.0)
        return result

    @app.post("/api/gui/scan-project", response_model=ParsedProjectResult)
    async def scan_project(req: ProjectScanRequest):
        """Parse a single game itch.io / GitHub page to auto-fill Submit Game."""
        if not req.url and not req.raw_text:
            return JSONResponse(
                status_code=422,
                content={"detail": "Вкажіть URL гри / репозиторію або вставте опис проєкту."},
            )
        try:
            if req.url and req.url.strip():
                page = await fetch_jam_page(
                    req.url.strip(), allow_private=app.state.allow_private_urls
                )
            else:
                raw = req.raw_text or ""
                if "<html" in raw.lower() or "<div" in raw.lower():
                    page = parse_html_content(raw, url="pasted://project-html")
                else:
                    first_line = raw.strip().splitlines()[0][:100] if raw.strip() else "Game"
                    page = ScrapedPage(
                        url="pasted://project-text", title=first_line, text=raw[:15000]
                    )
        except UnsafeURLError as exc:
            return JSONResponse(status_code=400, content={"detail": str(exc)})
        except httpx.HTTPError as exc:
            return JSONResponse(status_code=502, content={"detail": f"Помилка завантаження: {exc}"})

        result = await parse_project_page(page, req.llm)
        record_activity("SCAN_GAME", result.source_url, 200, result.provider_used, 0.0)
        return result

    @app.post("/api/gui/scan/batch")
    async def batch_scan(req: BatchScanRequest):
        results: list[dict[str, Any]] = []
        for raw_url in req.urls:
            url = raw_url.strip()
            if not url:
                continue
            try:
                page = await fetch_jam_page(url, allow_private=app.state.allow_private_urls)
                parsed = await parse_jam_page(page, req.llm)
                store.save_scan(parsed)
                results.append({"url": url, "ok": True, "result": parsed.model_dump()})
            except Exception as exc:
                results.append({"url": url, "ok": False, "error": str(exc)})
        return {"total": len(results), "results": results}

    @app.get("/api/gui/history")
    async def get_history(limit: int = Query(50, ge=1, le=200)):
        return [s.model_dump() for s in store.list_scans(limit=limit)]

    @app.delete("/api/gui/history/{scan_id}")
    async def delete_history_item(scan_id: str):
        deleted = store.delete_scan(scan_id)
        if not deleted:
            return JSONResponse(
                status_code=404, content={"detail": "Запис сканування не знайдено."}
            )
        return {"deleted": True, "scan_id": scan_id}

    @app.post("/api/gui/import")
    async def import_parsed_jam(req: ImportJamRequest):
        """Import a reviewed AI-parsed jam (and optional projects) into the upstream REST API."""
        jam_body = {
            "title": req.title,
            "theme": req.theme,
            "start_time": req.start_time,
            "submission_deadline": req.submission_deadline,
            "review_deadline": req.review_deadline,
            "penalty_per_hour_percent": req.penalty_per_hour_percent,
        }
        code, jam_data, ms = await api_client.request(
            "POST", "/jams", role="Organizer", json_body=jam_body
        )
        record_activity("POST", "/jams", code, "Organizer", ms)
        if code not in (200, 201):
            return JSONResponse(status_code=code, content=jam_data)

        jam_id = jam_data["id"]
        if req.activate_immediately:
            sc, st_data, sms = await api_client.request(
                "PATCH",
                f"/jams/{jam_id}/status",
                role="Organizer",
                json_body={"status": "Active"},
            )
            record_activity("PATCH", f"/jams/{jam_id}/status", sc, "Organizer", sms)
            if sc == 200 and isinstance(st_data, dict):
                jam_data = st_data

        imported_projects: list[dict[str, Any]] = []
        project_errors: list[dict[str, Any]] = []
        if req.import_projects and req.projects:
            for idx, proj in enumerate(req.projects, start=1):
                team_code, team_data, tms = await api_client.request(
                    "POST",
                    f"/jams/{jam_id}/teams",
                    role="Participant",
                    json_body={
                        "name": proj.team_name[:50] or f"Team {idx}",
                        "captain": {
                            "user_id": f"ai-cap-{jam_id[-6:]}-{idx}",
                            "name": f"{proj.team_name[:20]} Lead",
                            "specialization": "Gameplay Programmer",
                        },
                    },
                )
                record_activity("POST", f"/jams/{jam_id}/teams", team_code, "Participant", tms)
                if team_code not in (200, 201):
                    project_errors.append(
                        {"project": proj.title, "step": "team", "error": team_data}
                    )
                    continue

                sha = api_client.placeholder_sha256(f"{jam_id}:{proj.title}:{proj.build_url}")
                sub_code, sub_data, pms = await api_client.request(
                    "POST",
                    f"/jams/{jam_id}/submissions",
                    role="Participant",
                    json_body={
                        "team_id": team_data["id"],
                        "title": proj.title,
                        "engine": proj.engine or "Custom",
                        "git_url": proj.git_url,
                        "commit_hash": proj.commit_hash,
                        "sha256_checksum": sha,
                        "build_url": proj.build_url or "https://itch.io",
                        "build_size_mb": min(500.0, max(1.0, proj.build_size_mb)),
                        "asset_inventory": proj.assets,
                        "genres": [g for g in proj.genres if g in VALID_GENRES][:3],
                    },
                )
                record_activity("POST", f"/jams/{jam_id}/submissions", sub_code, "Participant", pms)
                if sub_code in (200, 201):
                    imported_projects.append(sub_data)
                else:
                    project_errors.append(
                        {"project": proj.title, "step": "submission", "error": sub_data}
                    )

        if req.scan_id:
            store.mark_imported(req.scan_id, jam_id)

        return {
            "jam": jam_data,
            "imported_projects": imported_projects,
            "project_errors": project_errors,
        }

    # ── Demo Seed ─────────────────────────────────────────────────────
    @app.post("/api/gui/demo-seed")
    async def demo_seed():
        """Seed a rich sample jam, teams, submissions, and evaluations via the REST API."""
        now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
        jam_payload = {
            "title": "Winter Indie Jam 2026",
            "theme": "Тепло серед криги",
            "start_time": (now - timedelta(days=1)).isoformat(),
            "submission_deadline": (now + timedelta(days=2)).isoformat(),
            "review_deadline": (now + timedelta(days=4)).isoformat(),
            "penalty_per_hour_percent": 5.0,
        }
        code, jam, ms = await api_client.request(
            "POST", "/jams", role="Organizer", json_body=jam_payload
        )
        record_activity("POST", "/jams", code, "Organizer", ms)
        if code not in (200, 201):
            return JSONResponse(status_code=code, content=jam)

        jid = jam["id"]
        await api_client.request(
            "PATCH", f"/jams/{jid}/status", role="Organizer", json_body={"status": "Active"}
        )

        samples = [
            (
                "PixelCrafters",
                "cap-pixel",
                "Frostbite Odyssey",
                "Godot 4.3",
                ["Platformer", "Puzzle"],
                "https://github.com/pixelcrafters/frostbite-game.git",
                "https://pixelcrafters.itch.io/frostbite-odyssey",
                120.0,
                (5, 4, 4, 5, 5),
                "Відмінна оптимізація шейдерів у Godot 4.3 та влучна атмосфера.",
            ),
            (
                "RetroSquad",
                "cap-retro",
                "Neon Dash",
                "Unity 2022",
                ["Platformer", "Action"],
                "https://github.com/retrosquad/neon-dash.git",
                "https://retrosquad.gamejolt.io/neon-dash",
                210.0,
                (4, 4, 4, 4, 4),
                "Динамічний геймплей і чистий ігровий цикл.",
            ),
            (
                "NightOwl Devs",
                "cap-owl",
                "Echoes of Signal",
                "Godot 4.3",
                ["Horror", "Adventure"],
                "https://github.com/nightowl/echoes-signal.git",
                "https://nightowl.itch.io/echoes-of-signal",
                185.0,
                (5, 5, 4, 5, 4),
                "Сильний саунд-дизайн і напружена подача теми.",
            ),
            (
                "GearWorks",
                "cap-gear",
                "Clockwork Tavern",
                "Unreal Engine 5",
                ["RPG", "Simulation"],
                "https://github.com/gearworks/clockwork-tavern.git",
                "https://gearworks.itch.io/clockwork-tavern",
                430.0,
                (4, 4, 5, 4, 4),
                "Вражаючий візуальний стиль для 48 годин розробки.",
            ),
        ]

        created_subs = []
        for (
            team_name,
            cap_id,
            title,
            engine,
            genres,
            git_url,
            build_url,
            size_mb,
            scores,
            cmt,
        ) in samples:
            tc, team, _ = await api_client.request(
                "POST",
                f"/jams/{jid}/teams",
                role="Participant",
                json_body={
                    "name": team_name,
                    "captain": {
                        "user_id": f"{cap_id}-{jid[-4:]}",
                        "name": team_name,
                        "specialization": "Gameplay Programmer",
                    },
                },
            )
            if tc not in (200, 201):
                continue
            sha = api_client.placeholder_sha256(f"{jid}:{title}")
            sc, sub, _ = await api_client.request(
                "POST",
                f"/jams/{jid}/submissions",
                role="Participant",
                json_body={
                    "team_id": team["id"],
                    "title": title,
                    "engine": engine,
                    "git_url": git_url,
                    "commit_hash": "e4d909c290d0fb1ca068ffaddf22cbd0a6042db5",
                    "sha256_checksum": sha,
                    "build_url": build_url,
                    "build_size_mb": size_mb,
                    "asset_inventory": ["Kenney CC0 Pack", "Freesound Ambience"],
                    "genres": genres,
                },
            )
            if sc in (200, 201):
                created_subs.append(sub)
                await api_client.request(
                    "POST",
                    f"/submissions/{sub['id']}/evaluations",
                    role="Judge",
                    json_body={
                        "judge_id": "judge-07",
                        "gameplay_score": scores[0],
                        "theme_score": scores[1],
                        "visual_score": scores[2],
                        "audio_score": scores[3],
                        "code_quality": scores[4],
                        "originality_score": scores[1],
                        "feedback_comment": cmt,
                    },
                )

        return {"jam": jam, "submissions_created": len(created_subs)}

    # ── Export Helpers ────────────────────────────────────────────────
    @app.get("/api/gui/export/leaderboard/{jam_id}")
    async def export_leaderboard_csv(jam_id: str):
        code, data, _ = await api_client.request("GET", f"/jams/{jam_id}/leaderboard", role="Guest")
        if code != 200 or not isinstance(data, list):
            return JSONResponse(status_code=code, content=data)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "rank",
                "submission_id",
                "title",
                "team_id",
                "gameplay_score",
                "theme_score",
                "raw_score",
                "penalty_points",
                "final_score",
            ]
        )
        for row in data:
            writer.writerow(
                [
                    row.get("rank"),
                    row.get("submission_id"),
                    row.get("title"),
                    row.get("team_id"),
                    row.get("gameplay_score"),
                    row.get("theme_score"),
                    row.get("raw_score"),
                    row.get("penalty_points"),
                    row.get("final_score"),
                ]
            )
        return PlainTextResponse(
            buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="leaderboard_{jam_id}.csv"'},
        )

    @app.get("/api/gui/export/history")
    async def export_history_csv():
        items = store.list_scans(limit=500)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "scan_id",
                "created_at",
                "source_url",
                "title",
                "theme",
                "provider_used",
                "confidence_score",
                "genres",
                "imported_jam_id",
            ]
        )
        for it in items:
            writer.writerow(
                [
                    it.scan_id,
                    it.created_at,
                    it.source_url,
                    it.title,
                    it.theme,
                    it.provider_used,
                    it.confidence_score,
                    ", ".join(it.recommended_genres),
                    it.imported_jam_id or "",
                ]
            )
        return PlainTextResponse(
            buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="scan_history.csv"'},
        )

    # ── Upstream REST API Proxy ───────────────────────────────────────
    @app.api_route(
        "/api/upstream/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"]
    )
    async def upstream_proxy(
        full_path: str,
        request: Request,
        x_user_role: str = Header("Guest", alias="X-User-Role"),
    ):
        params = dict(request.query_params)
        body = None
        if request.method in ("POST", "PUT", "PATCH"):
            raw = await request.body()
            if raw:
                body = await request.json()
        return await proxy(request.method, f"/{full_path}", x_user_role, params=params, body=body)

    # ── Static GUI ────────────────────────────────────────────────────
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC_DIR / "index.html")

    return app
