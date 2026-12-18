"""Pydantic schemas for the Game Jam Analyzer Studio GUI and AI/LLM scanner."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum

from pydantic import BaseModel, Field

VALID_GENRES: tuple[str, ...] = (
    "Action",
    "Adventure",
    "Horror",
    "Platformer",
    "Puzzle",
    "RPG",
    "Roguelike",
    "Simulation",
    "Strategy",
    "Visual Novel",
)


class LLMProvider(StrEnum):
    """Supported AI/LLM extraction backends."""

    AUTO = "auto"
    GEMINI = "gemini"
    OLLAMA = "ollama"
    LMSTUDIO = "lmstudio"
    LLAMACPP = "llamacpp"
    BASALT = "basalt"
    OPENAI_COMPAT = "openai_compat"
    HEURISTIC = "heuristic"


LOCAL_LLM_PRESETS: dict[str, dict[str, str]] = {
    "ollama": {
        "label": "Ollama (Local)",
        "provider": "ollama",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen2.5:7b-instruct",
        "hint": "Запуск: ollama run qwen2.5:7b-instruct (порт 11434)",
    },
    "lmstudio": {
        "label": "LM Studio",
        "provider": "lmstudio",
        "base_url": "http://127.0.0.1:1234/v1",
        "default_model": "local-model",
        "hint": "Увімкніть Local Server у LM Studio (порт 1234, CORS ON)",
    },
    "llamacpp": {
        "label": "llama.cpp (llama-server)",
        "provider": "llamacpp",
        "base_url": "http://127.0.0.1:8081/v1",
        "default_model": "local-gguf",
        "hint": "Запуск: llama-server -m model.gguf --port 8081 -c 8192",
    },
    "basalt": {
        "label": "Basalt (OpenAI-compat)",
        "provider": "basalt",
        "base_url": "http://127.0.0.1:8000/v1",
        "default_model": "default",
        "hint": "Локальний сервер Basalt / vLLM / KoboldCpp з API /v1/chat/completions",
    },
    "openai_compat": {
        "label": "Custom OpenAI-Compatible",
        "provider": "openai_compat",
        "base_url": "http://127.0.0.1:8080/v1",
        "default_model": "local-model",
        "hint": "Jan, LocalAI, OpenRouter, vLLM або будь-який сумісний /v1 ендпоінт",
    },
    "gemini": {
        "label": "Google Gemini (Cloud)",
        "provider": "gemini",
        "base_url": "",
        "default_model": "gemini-4-hydrogen",
        "hint": "Потрібен GEMINI_API_KEY (Interactions API)",
    },
    "heuristic": {
        "label": "Heuristic (Zero-Key Offline)",
        "provider": "heuristic",
        "base_url": "",
        "default_model": "builtin-heuristic-v1",
        "hint": "Працює миттєво без нейронок (JSON-LD, OpenGraph, дати, жанри)",
    },
}


class LLMConfig(BaseModel):
    """Runtime LLM configuration (never persisted with raw secrets to git)."""

    provider: LLMProvider = LLMProvider.AUTO
    model: str = "gemini-4-hydrogen"
    api_key: str | None = Field(default=None, description="Optional API key override for session.")
    base_url: str = Field(
        default="http://127.0.0.1:11434/v1",
        description="OpenAI-compatible endpoint (Ollama, LM Studio, llama.cpp, Basalt, etc.).",
    )
    temperature: float = Field(default=0.1, ge=0.0, le=1.5)
    follow_subpages: bool = Field(
        default=True,
        description="Fetch up to 2 same-origin /rules or /entries links for richer context.",
    )
    timeout_sec: float = Field(default=60.0, ge=5.0, le=300.0)


class LLMProbeRequest(BaseModel):
    """Request to test connectivity and list models on a local/remote LLM server."""

    provider: LLMProvider = LLMProvider.OLLAMA
    base_url: str = "http://127.0.0.1:11434/v1"
    api_key: str | None = None


class ProjectScanRequest(BaseModel):
    """Request to scan a single game/repo URL or raw text to auto-fill Submit Game."""

    url: str | None = None
    raw_text: str | None = None
    llm: LLMConfig = Field(default_factory=LLMConfig)


class ParsedProjectExtraction(BaseModel):
    """Structured extraction schema for a single game submission."""

    title: str = Field(description="Game title.")
    engine: str = Field(default="Custom", description="Game engine (Godot, Unity, Unreal, etc.).")
    genres: list[str] = Field(default_factory=list, description="Up to 3 normative genres.")
    git_url: str | None = Field(default=None, description="Public GitHub/GitLab URL if found.")
    build_url: str | None = Field(default=None, description="Itch.io/GameJolt/WebGL URL if found.")
    build_size_mb: float | None = Field(
        default=None, ge=0.1, le=500.0, description="Estimated build size in MB if mentioned."
    )
    assets: list[str] = Field(
        default_factory=list, description="Mentioned third-party assets or libraries."
    )
    summary: str = Field(default="", description="Short 1-2 sentence description.")
    confidence_score: float = Field(default=0.65, ge=0.0, le=1.0)
    warnings: list[str] = Field(default_factory=list)


class ParsedProjectResult(BaseModel):
    """Normalized game auto-fill payload ready for Submit Game form."""

    source_url: str
    provider_used: str
    model_used: str
    title: str
    engine: str
    genres: list[str] = Field(default_factory=list)
    git_url: str = ""
    build_url: str = ""
    build_size_mb: float = 50.0
    assets: list[str] = Field(default_factory=list)
    summary: str = ""
    confidence_score: float = 0.65
    warnings: list[str] = Field(default_factory=list)


class ParsedSubmissionCandidate(BaseModel):
    """Game project discovered on a jam page that can be imported as a submission."""

    title: str = Field(..., min_length=1, max_length=150)
    team_name: str = Field(default="Indie Team", max_length=50)
    engine: str = Field(default="Custom / Unknown", max_length=80)
    genres: list[str] = Field(default_factory=list)
    git_url: str = Field(default="https://github.com/example/jam-game.git")
    commit_hash: str = Field(default="0000000000000000000000000000000000000000")
    build_url: str = Field(default="")
    build_size_mb: float = Field(default=50.0, ge=0.1, le=500.0)
    assets: list[str] = Field(default_factory=list)


class ParsedJamExtraction(BaseModel):
    """Structured output schema requested directly from the LLM."""

    title: str = Field(description="Game jam event title (3-100 chars).")
    theme: str = Field(description="Main theme or prompt of the jam.")
    description: str = Field(default="", description="Short summary of the game jam.")
    rules_summary: str = Field(default="", description="Key submission/eligibility rules.")
    prize_info: str = Field(default="", description="Prizes or awards if mentioned.")
    start_time_iso: str | None = Field(
        default=None, description="ISO 8601 UTC start datetime if found, else null."
    )
    submission_deadline_iso: str | None = Field(
        default=None, description="ISO 8601 UTC submission deadline if found, else null."
    )
    review_deadline_iso: str | None = Field(
        default=None, description="ISO 8601 UTC voting/judging deadline if found, else null."
    )
    penalty_per_hour_percent: float = Field(
        default=5.0,
        ge=0.0,
        le=100.0,
        description="Suggested late penalty % per hour (default 5.0).",
    )
    engines_mentioned: list[str] = Field(
        default_factory=list, description="Game engines mentioned (Unity, Godot, Unreal, etc.)."
    )
    recommended_genres: list[str] = Field(
        default_factory=list,
        description="Up to 3 genres from the normative taxonomy.",
    )
    confidence_score: float = Field(
        default=0.65,
        ge=0.0,
        le=1.0,
        description="Extraction confidence in [0.0, 1.0].",
    )
    detected_projects: list[ParsedSubmissionCandidate] = Field(
        default_factory=list, description="Optional list of discovered game submissions."
    )
    warnings: list[str] = Field(
        default_factory=list, description="Missing or inferred fields the user should review."
    )


class ParsedJamResult(BaseModel):
    """Normalized scan result ready for human review and one-click API import."""

    scan_id: str
    source_url: str
    provider_used: str
    model_used: str
    scraped_title: str = ""
    scraped_excerpt: str = ""
    links_found: int = 0
    title: str
    theme: str
    description: str = ""
    rules_summary: str = ""
    prize_info: str = ""
    start_time: str
    submission_deadline: str
    review_deadline: str
    penalty_per_hour_percent: float = 5.0
    engines_mentioned: list[str] = Field(default_factory=list)
    recommended_genres: list[str] = Field(default_factory=list)
    confidence_score: float = 0.65
    detected_projects: list[ParsedSubmissionCandidate] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    imported_jam_id: str | None = None


class ScanRequest(BaseModel):
    """Request to scan a single game jam URL or raw pasted text."""

    url: str | None = None
    raw_text: str | None = None
    follow_subpages: bool = True
    llm: LLMConfig = Field(default_factory=LLMConfig)


class BatchScanRequest(BaseModel):
    """Request to scan multiple game jam URLs sequentially."""

    urls: list[str] = Field(..., min_length=1, max_length=10)
    llm: LLMConfig = Field(default_factory=LLMConfig)


class ImportJamRequest(BaseModel):
    """Human-reviewed payload to import a parsed jam (and optional projects) into the API."""

    scan_id: str | None = None
    title: str = Field(..., min_length=3, max_length=100)
    theme: str = Field(..., min_length=1, max_length=200)
    start_time: str
    submission_deadline: str
    review_deadline: str
    penalty_per_hour_percent: float = Field(default=5.0, ge=0.0, le=100.0)
    activate_immediately: bool = True
    import_projects: bool = False
    projects: list[ParsedSubmissionCandidate] = Field(default_factory=list)


def default_schedule() -> tuple[str, str, str]:
    """Return sensible future UTC schedule satisfying start < submission < review."""
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    start = now + timedelta(days=1)
    sub_dl = start + timedelta(days=3)
    rev_dl = sub_dl + timedelta(days=2)
    return start.isoformat(), sub_dl.isoformat(), rev_dl.isoformat()
