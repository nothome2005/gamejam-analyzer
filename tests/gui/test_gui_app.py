"""Tests for Game Jam Analyzer Studio (scraper, LLM parsers, SQLite store, BFF API)."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from gui_app.llm_parser import (
    clean_and_extract_json,
    heuristic_extract,
    parse_jam_page,
    parse_project_page,
    parse_with_openai_compat,
    probe_llm_server,
)
from gui_app.schemas import VALID_GENRES, LLMConfig, LLMProbeRequest, LLMProvider
from gui_app.scraper import (
    ScrapedPage,
    UnsafeURLError,
    fetch_jam_with_subpages,
    parse_html_content,
    validate_public_url,
)
from gui_app.server import create_gui_app
from gui_app.storage import ScanHistoryStore
from src.api.app import app as upstream_app
from src.api.state import services

SAMPLE_JAM_HTML = """<!doctype html>
<html>
<head>
  <title>Winter Frost Jam 2027 - itch.io</title>
  <meta property="og:description" content="Create a cozy winter platformer or puzzle game in 48 hours." />
  <script type="application/ld+json">
  {
    "@context": "https://schema.org",
    "@type": "Event",
    "name": "Winter Frost Jam 2027",
    "startDate": "2027-01-10T10:00:00Z",
    "endDate": "2027-01-12T10:00:00Z",
    "description": "Annual indie winter jam."
  }
  </script>
</head>
<body>
  <h1>Winter Frost Jam 2027</h1>
  <p>Theme: Warmth in the Ice</p>
  <p>Rules: Submit before deadline. Late penalty: 7.5% per hour. Max build size 500 MB.</p>
  <p>Prize pool: $1,000 for top 3 entries.</p>
  <p>Engines welcome: Godot 4.3, Unity, Unreal Engine 5.</p>
  <p>Popular genres: platformer, puzzle, horror.</p>
  <a href="https://pixelcrafters.itch.io/ice-beacon">Ice Beacon</a>
  <a href="https://github.com/aurora-devs/frost-signal">Frost Signal</a>
</body>
</html>"""


@pytest.fixture(autouse=True)
def reset_upstream():
    services.reset()
    yield
    services.reset()


@pytest.fixture
def gui_client(tmp_path: Path):
    db_path = tmp_path / "test_history.db"
    app = create_gui_app(embedded_app=upstream_app, db_path=db_path, allow_private_urls=False)
    with TestClient(app) as client:
        yield client


# ── SSRF & HTML Extraction Tests ─────────────────────────────────────
@pytest.mark.parametrize(
    "bad_url",
    [
        "file:///etc/passwd",
        "ftp://example.com/jam",
        "http://localhost:8000/jams",
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.1/",
        "not-a-url",
    ],
)
def test_ssrf_blocks_unsafe_urls(bad_url: str):
    with pytest.raises(UnsafeURLError):
        validate_public_url(bad_url)


def test_html_parser_extracts_json_ld_meta_and_links():
    page = parse_html_content(SAMPLE_JAM_HTML, "https://itch.io/jam/winter-frost-2027")
    assert page.title == "Winter Frost Jam 2027 - itch.io"
    assert "48 hours" in page.description
    assert len(page.json_ld_events) == 1
    assert page.json_ld_events[0]["name"] == "Winter Frost Jam 2027"
    assert any("ice-beacon" in href for href, _ in page.links)
    assert any("frost-signal" in href for href, _ in page.links)


# ── Heuristic Parser Tests ───────────────────────────────────────────
def test_heuristic_extract_all_fields():
    page = parse_html_content(SAMPLE_JAM_HTML, "https://itch.io/jam/winter-frost-2027")
    ex = heuristic_extract(page)
    assert ex.title == "Winter Frost Jam 2027"
    assert ex.theme == "Warmth in the Ice"
    assert ex.penalty_per_hour_percent == 7.5
    assert "Godot" in ex.engines_mentioned
    assert "Unity" in ex.engines_mentioned
    assert set(ex.recommended_genres).issubset(set(VALID_GENRES))
    assert len(ex.recommended_genres) <= 3
    assert "Platformer" in ex.recommended_genres
    assert len(ex.detected_projects) == 2
    assert ex.confidence_score >= 0.75


# ── OpenAI-compatible / Ollama Parser Test ───────────────────────────
@pytest.mark.anyio
async def test_openai_compat_parser_mocked():
    fake_payload = {
        "title": "AI Scanned Jam",
        "theme": "Echoes",
        "description": "Parsed by mocked Ollama",
        "rules_summary": "Original assets only",
        "prize_info": "$500",
        "start_time_iso": "2027-02-01T10:00:00Z",
        "submission_deadline_iso": "2027-02-03T10:00:00Z",
        "review_deadline_iso": "2027-02-05T10:00:00Z",
        "penalty_per_hour_percent": 4.0,
        "engines_mentioned": ["Godot"],
        "recommended_genres": ["Puzzle", "InvalidFakeGenre", "Horror"],
        "confidence_score": 0.94,
        "detected_projects": [],
        "warnings": [],
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps(fake_payload)}}]},
        )

    page = ScrapedPage(url="https://example.com/jam", title="Echo Jam", text="Theme: Echoes")
    cfg = LLMConfig(provider=LLMProvider.OPENAI_COMPAT, model="llama3.1", api_key="test-key")
    parsed, model_name = await parse_with_openai_compat(
        page, cfg, transport=httpx.MockTransport(handler)
    )
    assert model_name == "llama3.1"
    assert parsed.title == "AI Scanned Jam"

    # Full normalization filters invalid genres
    normalized = await parse_jam_page(page, cfg, openai_transport=httpx.MockTransport(handler))
    assert normalized.provider_used == "openai_compat"
    assert normalized.recommended_genres == ["Puzzle", "Horror"]
    assert normalized.confidence_score == 0.94


# ── Google Gemini Interactions API Parser Test (mocked SDK) ──────────
@pytest.mark.anyio
async def test_gemini_interactions_parser_mocked(monkeypatch: pytest.MonkeyPatch):
    captured: dict = {}
    gemini_json = json.dumps(
        {
            "title": "Gemini Parsed Jam",
            "theme": "Neon Frost",
            "start_time_iso": "2027-03-01T12:00:00Z",
            "submission_deadline_iso": "2027-03-04T12:00:00Z",
            "review_deadline_iso": "2027-03-06T12:00:00Z",
            "recommended_genres": ["Action", "Platformer"],
            "confidence_score": 0.97,
        }
    )

    class FakeInteraction:
        output_text = gemini_json

    class FakeInteractions:
        def create(self, **kwargs):
            captured.update(kwargs)
            return FakeInteraction()

    class FakeClient:
        def __init__(self, api_key: str):
            captured["api_key"] = api_key
            self.interactions = FakeInteractions()

    fake_genai_mod = types.ModuleType("google.genai")
    fake_genai_mod.Client = FakeClient
    fake_google_mod = types.ModuleType("google")
    fake_google_mod.genai = fake_genai_mod

    monkeypatch.setitem(sys.modules, "google", fake_google_mod)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai_mod)

    page = ScrapedPage(url="https://example.com/neon", title="Neon", text="Neon Frost")
    cfg = LLMConfig(provider=LLMProvider.GEMINI, model="gemini-4-hydrogen", api_key="fake-key")
    result = await parse_jam_page(page, cfg)

    assert result.provider_used == "gemini"
    assert result.model_used == "gemini-4-hydrogen"
    assert result.title == "Gemini Parsed Jam"
    assert captured["response_format"]["type"] == "text"
    assert captured["response_format"]["mime_type"] == "application/json"
    assert "schema" in captured["response_format"]


# ── SQLite History Store Test ────────────────────────────────────────
def test_sqlite_history_store_roundtrip(tmp_path: Path):
    store = ScanHistoryStore(db_path=tmp_path / "hist.db")
    page = parse_html_content(SAMPLE_JAM_HTML, "https://itch.io/jam/winter-frost-2027")
    ex = heuristic_extract(page)

    from gui_app.schemas import ParsedJamResult

    rec = ParsedJamResult(
        scan_id="scan-abc123",
        source_url=page.url,
        provider_used="heuristic",
        model_used="builtin-heuristic-v1",
        title=ex.title,
        theme=ex.theme,
        start_time="2027-01-10T10:00:00+00:00",
        submission_deadline="2027-01-12T10:00:00+00:00",
        review_deadline="2027-01-14T10:00:00+00:00",
        confidence_score=ex.confidence_score,
    )
    store.save_scan(rec)
    assert len(store.list_scans()) == 1
    store.mark_imported("scan-abc123", "jam-999")
    assert store.get_scan("scan-abc123").imported_jam_id == "jam-999"
    assert store.delete_scan("scan-abc123") is True
    assert store.get_scan("scan-abc123") is None


# ── End-to-End GUI BFF + Upstream API Flow Tests ─────────────────────
def test_gui_serves_index_and_status(gui_client: TestClient):
    r = gui_client.get("/")
    assert r.status_code == 200
    assert "GameJam" in r.text

    st = gui_client.get("/api/gui/status")
    assert st.status_code == 200
    data = st.json()
    assert data["upstream_ok"] is True
    assert data["api_mode"] == "embedded"
    assert len(data["valid_genres"]) == 10


def test_gui_scan_raw_html_import_and_csv_export(gui_client: TestClient):
    scan = gui_client.post(
        "/api/gui/scan",
        json={"raw_text": SAMPLE_JAM_HTML, "llm": {"provider": "heuristic"}},
    )
    assert scan.status_code == 200
    parsed = scan.json()
    assert parsed["title"] == "Winter Frost Jam 2027"
    assert len(parsed["detected_projects"]) == 2

    imp = gui_client.post(
        "/api/gui/import",
        json={
            "scan_id": parsed["scan_id"],
            "title": parsed["title"],
            "theme": parsed["theme"],
            "start_time": parsed["start_time"],
            "submission_deadline": parsed["submission_deadline"],
            "review_deadline": parsed["review_deadline"],
            "penalty_per_hour_percent": parsed["penalty_per_hour_percent"],
            "activate_immediately": True,
            "import_projects": True,
            "projects": parsed["detected_projects"],
        },
    )
    assert imp.status_code == 200
    imp_data = imp.json()
    jam_id = imp_data["jam"]["id"]
    assert imp_data["jam"]["status"] == "Active"
    assert len(imp_data["imported_projects"]) == 2

    # History remembers import link
    hist = gui_client.get("/api/gui/history").json()
    assert hist[0]["imported_jam_id"] == jam_id

    # CSV export works
    csv_resp = gui_client.get(f"/api/gui/export/leaderboard/{jam_id}")
    assert csv_resp.status_code == 200
    assert "rank,submission_id,title" in csv_resp.text


def test_gui_demo_seed_and_rbac_proxy(gui_client: TestClient):
    seed = gui_client.post("/api/gui/demo-seed")
    assert seed.status_code == 200
    jid = seed.json()["jam"]["id"]
    assert seed.json()["submissions_created"] == 4

    # Transition to Under Review and test RBAC 403 for Guest vs 200 for Judge
    assert (
        gui_client.patch(
            f"/api/upstream/jams/{jid}/status",
            json={"status": "Under Review"},
            headers={"X-User-Role": "Organizer"},
        ).status_code
        == 200
    )
    assert (
        gui_client.get(
            f"/api/upstream/jams/{jid}/submissions", headers={"X-User-Role": "Guest"}
        ).status_code
        == 403
    )
    judge_subs = gui_client.get(
        f"/api/upstream/jams/{jid}/submissions", headers={"X-User-Role": "Judge"}
    )
    assert judge_subs.status_code == 200
    assert len(judge_subs.json()) == 4

    # Analytics & catalog work
    assert len(gui_client.get("/api/upstream/analytics/engines").json()) >= 2
    assert len(gui_client.get("/api/upstream/analytics/genres").json()) >= 3
    assert len(gui_client.get("/api/upstream/catalog/projects?genre=Platformer").json()) == 2


def test_gui_scan_rejects_ssrf_url(gui_client: TestClient):
    r = gui_client.post(
        "/api/gui/scan",
        json={"url": "http://127.0.0.1:8000/health", "llm": {"provider": "heuristic"}},
    )
    assert r.status_code == 400


# ── Local LLM Enhancements (Ollama / LM Studio / llama.cpp / Basalt) ─
def test_clean_and_extract_json_handles_think_tags_and_trailing_commas():
    messy = (
        "<think>Let me analyze the jam carefully...</think>\n"
        "Here is your JSON:\n"
        "```json\n"
        '{"title": "Basalt Jam", "genres": ["Puzzle",],}\n'
        "```\nHope this helps!"
    )
    cleaned = clean_and_extract_json(messy)
    data = json.loads(cleaned)
    assert data["title"] == "Basalt Jam"
    assert data["genres"] == ["Puzzle"]


@pytest.mark.anyio
async def test_local_llm_downgrades_response_format_and_repairs_json():
    calls: list[dict] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        calls.append(body)
        # Reject json_schema (like older llama.cpp / Basalt)
        if body.get("response_format", {}).get("type") == "json_schema":
            return httpx.Response(400, json={"error": "json_schema unsupported"})
        # First valid completion returns broken JSON missing required 'theme'
        if len(calls) == 2:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": '<think>hmm</think>{"title": "Local Jam"}'}}
                    ]
                },
            )
        # Second (repair) turn fixes it
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "title": "Local Jam Repaired",
                                    "theme": "Clockwork",
                                    "recommended_genres": ["Strategy"],
                                }
                            )
                        }
                    }
                ]
            },
        )

    page = ScrapedPage(url="https://example.com/local", title="Local", text="Clockwork")
    cfg = LLMConfig(
        provider=LLMProvider.LLAMACPP,
        base_url="http://127.0.0.1:8081/v1",
        model="qwen2.5-7b-gguf",
    )
    res = await parse_jam_page(page, cfg, openai_transport=httpx.MockTransport(handler))
    assert res.provider_used == "llamacpp"
    assert res.title == "Local Jam Repaired"
    assert res.theme == "Clockwork"
    assert res.recommended_genres == ["Strategy"]
    assert len(calls) == 3  # 400 downgrade + broken attempt + repair retry


@pytest.mark.anyio
async def test_probe_llm_server_openai_and_ollama_fallback():
    async def openai_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "qwen2.5-7b-instruct"}]})
        return httpx.Response(404)

    res = await probe_llm_server(
        LLMProbeRequest(provider=LLMProvider.LMSTUDIO, base_url="http://127.0.0.1:1234/v1"),
        transport=httpx.MockTransport(openai_ok),
    )
    assert res["online"] is True
    assert res["models"] == ["qwen2.5-7b-instruct"]

    async def ollama_fallback(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]})
        return httpx.Response(404)

    res2 = await probe_llm_server(
        LLMProbeRequest(provider=LLMProvider.OLLAMA, base_url="http://127.0.0.1:11434"),
        transport=httpx.MockTransport(ollama_fallback),
    )
    assert res2["online"] is True
    assert res2["models"] == ["qwen3:8b"]


@pytest.mark.anyio
async def test_fetch_jam_with_subpages_same_origin_only():
    pages = {
        "https://itch.io/jam/cool": (
            "<html><title>Cool Jam</title><body>"
            '<a href="/jam/cool/rules">Rules</a>'
            '<a href="https://evil.example.com/rules">Other</a>'
            "</body></html>"
        ),
        "https://itch.io/jam/cool/rules": (
            "<html><title>Rules</title><body><p>Late penalty: 10% per hour.</p></body></html>"
        ),
    }

    async def handler(request: httpx.Request) -> httpx.Response:
        html = pages.get(str(request.url))
        if html is None:
            return httpx.Response(404)
        return httpx.Response(200, text=html, headers={"content-type": "text/html"})

    page = await fetch_jam_with_subpages(
        "https://itch.io/jam/cool",
        follow_subpages=True,
        allow_private=True,
        transport=httpx.MockTransport(handler),
    )
    assert "Late penalty: 10% per hour" in page.text
    assert "evil.example.com" not in page.text


@pytest.mark.anyio
async def test_parse_project_page_and_presets_endpoint(gui_client: TestClient):
    presets = gui_client.get("/api/gui/llm/presets")
    assert presets.status_code == 200
    keys = set(presets.json().keys())
    assert {
        "ollama",
        "lmstudio",
        "llamacpp",
        "basalt",
        "openai_compat",
        "gemini",
        "heuristic",
    }.issubset(keys)

    proj_html = (
        "<html><title>Ice Beacon by PixelCrafters - itch.io</title>"
        '<meta name="description" content="A cozy Godot 4.3 puzzle platformer (42 MB).">'
        '<body><a href="https://github.com/pixelcrafters/ice-beacon">Source</a></body></html>'
    )
    resp = gui_client.post(
        "/api/gui/scan-project",
        json={"raw_text": proj_html, "llm": {"provider": "heuristic"}},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Ice Beacon"
    assert "Godot" in data["engine"]
    assert data["build_size_mb"] == 42.0
    assert data["git_url"] == "https://github.com/pixelcrafters/ice-beacon"
    assert "Platformer" in data["genres"] or "Puzzle" in data["genres"]

    # Also verify direct helper with mocked Basalt endpoint
    async def basalt_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "title": "Basalt Game",
                                    "engine": "Godot 4.3",
                                    "genres": ["Horror", "Puzzle"],
                                    "confidence_score": 0.91,
                                }
                            )
                        }
                    }
                ]
            },
        )

    parsed_proj = await parse_project_page(
        parse_html_content(proj_html, "https://pixelcrafters.itch.io/ice-beacon"),
        LLMConfig(provider=LLMProvider.BASALT, base_url="http://127.0.0.1:8000/v1"),
        openai_transport=httpx.MockTransport(basalt_handler),
    )
    assert parsed_proj.provider_used == "basalt"
    assert parsed_proj.title == "Basalt Game"
