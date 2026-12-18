"""Multi-provider AI/LLM parser optimized for local models and cloud Gemini.

Supported backends:
- Local OpenAI-compatible servers: **Ollama**, **LM Studio**, **llama.cpp**, **Basalt**,
  vLLM, Jan, LocalAI, KoboldCpp, OpenRouter, or any custom ``/v1/chat/completions`` endpoint.
- **Google Gemini** (``google-genai`` Interactions API, ``gemini-4-hydrogen``).
- **Built-in Smart Heuristic** parser (zero-key offline fallback).

Optimizations for small quantized local LLMs (3B–14B):
- Compact system prompt with explicit rules + one concise few-shot JSON example.
- Strips ``<think>...</think>`` reasoning blocks (DeepSeek-R1 / Qwen3 / Basalt).
- Strips markdown fences, extracts balanced ``{...}``, and removes trailing commas.
- Automatically downgrades ``response_format`` (``json_schema`` -> ``json_object`` -> plain)
  for maximum compatibility across llama.cpp, LM Studio, Ollama, and Basalt.
- Runs one automatic JSON-repair retry turn when validation fails.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, ValidationError

from .schemas import (
    VALID_GENRES,
    LLMConfig,
    LLMProbeRequest,
    LLMProvider,
    ParsedJamExtraction,
    ParsedJamResult,
    ParsedProjectExtraction,
    ParsedProjectResult,
    ParsedSubmissionCandidate,
    default_schedule,
)
from .scraper import ScrapedPage

_OPENAI_COMPAT_PROVIDERS = {
    LLMProvider.OLLAMA,
    LLMProvider.LMSTUDIO,
    LLMProvider.LLAMACPP,
    LLMProvider.BASALT,
    LLMProvider.OPENAI_COMPAT,
}

_ISO_DATE_RE = re.compile(
    r"\b(20\d{2}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})?)?)\b"
)
_MONTH_DATE_RE = re.compile(
    r"\b((?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+"
    r"\d{1,2}(?:st|nd|rd|th)?,?\s+20\d{2}(?:\s+at\s+\d{1,2}:\d{2}\s*(?:AM|PM)?)?)\b",
    re.IGNORECASE,
)
_THEME_RE = re.compile(
    r"(?:theme|тема)(?:\s+is|\s+of\s+the\s+jam)?\s*[:\-–—]\s*[\"«']?([^\n\"»'.]{3,120})",
    re.IGNORECASE,
)
_PENALTY_RE = re.compile(r"(-?\d{1,2}(?:\.\d+)?)\s*%\s*(?:per|/|за)\s*(?:hour|hr|год)", re.I)
_SIZE_MB_RE = re.compile(r"\b(\d{1,3}(?:\.\d+)?)\s*(?:MB|MiB|МБ)\b", re.I)
_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_TRAILING_COMMA_RE = re.compile(r",\s*([}\]])")

_ENGINE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Unity", re.compile(r"\bunity(?:\s+\d+(?:\.\d+)?)?\b", re.I)),
    ("Godot", re.compile(r"\bgodot(?:\s+\d+(?:\.\d+)?)?\b", re.I)),
    (
        "Unreal Engine",
        re.compile(r"\bunreal(?:\s+engine)?(?:\s+\d+(?:\.\d+)?)?\b|\bue[45]\b", re.I),
    ),
    ("GameMaker", re.compile(r"\bgamemaker(?:\s+studio)?\b", re.I)),
    ("Construct 3", re.compile(r"\bconstruct\s*3\b", re.I)),
    ("Ren'Py", re.compile(r"\bren'?py\b", re.I)),
    ("RPG Maker", re.compile(r"\brpg\s*maker\b", re.I)),
    ("Custom C++", re.compile(r"\bcustom\s+c\+\+|\bsdl2?\b|\braylib\b", re.I)),
    ("Phaser", re.compile(r"\bphaser\b", re.I)),
    ("Pygame", re.compile(r"\bpygame\b", re.I)),
    ("LÖVE2D", re.compile(r"\blove2d\b|\blöve\b", re.I)),
)

_GENRE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Action": ("action", "shooter", "fps", "arcade", "combat", "fight", "бойов", "екшн", "шутер"),
    "Adventure": ("adventure", "story", "exploration", "quest", "пригод", "квест"),
    "Horror": ("horror", "scary", "spooky", "creepy", "thriller", "хоро", "жах", "горор"),
    "Platformer": ("platformer", "platform", "jump", "metroidvania", "платформер"),
    "Puzzle": ("puzzle", "logic", "riddle", "sokoban", "match-3", "головолом", "пазл"),
    "RPG": ("rpg", "role-playing", "jrpg", "dungeon", "рольов"),
    "Roguelike": ("roguelike", "roguelite", "rogue", "permadeath", "рогалик"),
    "Simulation": ("simulation", "simulator", "tycoon", "farming", "cozy", "симулятор"),
    "Strategy": ("strategy", "tower defense", "rts", "turn-based", "tactics", "стратег"),
    "Visual Novel": ("visual novel", "dating sim", "interactive fiction", "візуальна новела"),
}

_JAM_SYSTEM_PROMPT = (
    "You are a precise data-extraction engine for Game Jam Analyzer.\n"
    "Output ONLY a single valid JSON object. No markdown fences, no commentary, no <think> tags.\n"
    "STRICT RULES:\n"
    "1. Never invent dates, URLs, prizes, or fake games not present in the source.\n"
    "2. If a field is missing, use null (for dates) or empty string/list, and explain in warnings (Ukrainian).\n"
    "3. Convert dates to ISO 8601 UTC (YYYY-MM-DDTHH:MM:SS+00:00).\n"
    f"4. recommended_genres: pick 0-3 items ONLY from: {', '.join(VALID_GENRES)}.\n"
    "5. detected_projects: extract up to 10 real game/repository entries from the LINKS list.\n"
    "6. Keep rules_summary and description concise (<= 3 sentences).\n"
    "FEW-SHOT EXAMPLE OUTPUT:\n"
    '{"title":"GMTK Game Jam 2026","theme":"Built to Scale","description":"48h indie jam.",'
    '"rules_summary":"Original code during jam; teams up to 4.","prize_info":"Showcase",'
    '"start_time_iso":"2026-08-01T16:00:00+00:00","submission_deadline_iso":"2026-08-03T16:00:00+00:00",'
    '"review_deadline_iso":"2026-08-07T16:00:00+00:00","penalty_per_hour_percent":5.0,'
    '"engines_mentioned":["Godot","Unity"],"recommended_genres":["Platformer","Puzzle"],'
    '"confidence_score":0.88,"detected_projects":[],"warnings":[]}'
)

_PROJECT_SYSTEM_PROMPT = (
    "You are a precise game-submission extractor for Game Jam Analyzer.\n"
    "Output ONLY one valid JSON object. No markdown, no commentary, no <think> tags.\n"
    f"genres: pick 0-3 items ONLY from: {', '.join(VALID_GENRES)}.\n"
    "Never invent URLs or sizes not present in the text; use null when missing.\n"
    "Keys: title, engine, genres, git_url, build_url, build_size_mb, assets, summary, confidence_score, warnings."
)


def clean_and_extract_json(raw_text: str) -> str:
    """Strip reasoning tags/markdown fences, locate balanced JSON object, and fix trailing commas."""
    text = _THINK_RE.sub("", raw_text).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I).strip()

    # Locate outermost balanced {...} if the model added prose before/after JSON
    start = text.find("{")
    if start != -1:
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if escaped:
                escaped = False
                continue
            if ch == "\\" and in_str:
                escaped = True
                continue
            if ch == '"':
                in_str = not in_str
                continue
            if in_str:
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    text = text[start : idx + 1]
                    break

    text = _TRAILING_COMMA_RE.sub(r"\1", text)
    return text.strip()


def _parse_any_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    s = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        pass

    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.I)
    cleaned = re.sub(r"\s+at\s+", " ", cleaned, flags=re.I).replace(",", "")
    for fmt in (
        "%B %d %Y %I:%M %p",
        "%b %d %Y %I:%M %p",
        "%B %d %Y %H:%M",
        "%b %d %Y %H:%M",
        "%B %d %Y",
        "%b %d %Y",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _normalize_genres(raw_genres: list[str]) -> list[str]:
    canonical = {g.lower(): g for g in VALID_GENRES}
    result: list[str] = []
    for item in raw_genres:
        low = item.strip().lower()
        if low in canonical and canonical[low] not in result:
            result.append(canonical[low])
        if len(result) == 3:
            break
    return result


def _normalize_schedule(
    start_raw: str | None,
    sub_raw: str | None,
    rev_raw: str | None,
    warnings: list[str],
) -> tuple[str, str, str]:
    def_start_s, def_sub_s, def_rev_s = default_schedule()
    start_dt = _parse_any_datetime(start_raw)
    sub_dt = _parse_any_datetime(sub_raw)
    rev_dt = _parse_any_datetime(rev_raw)

    if not start_dt and not sub_dt and not rev_dt:
        warnings.append(
            "На сторінці не знайдено явних дат — підставлено рекомендований майбутній розклад UTC."
        )
        return def_start_s, def_sub_s, def_rev_s

    if not start_dt and sub_dt:
        start_dt = sub_dt - timedelta(days=3)
        warnings.append("Дату старту не знайдено — обчислено як (дедлайн − 3 дні).")
    elif not start_dt:
        start_dt = datetime.fromisoformat(def_start_s)

    if not sub_dt or sub_dt <= start_dt:
        sub_dt = start_dt + timedelta(days=3)
        warnings.append(
            "Дедлайн подання скориговано для виконання start_time < submission_deadline."
        )

    if not rev_dt or rev_dt <= sub_dt:
        rev_dt = sub_dt + timedelta(days=2)
        warnings.append(
            "Дедлайн оцінювання не знайдено або ≤ дедлайну подання — встановлено (+2 дні)."
        )

    return start_dt.isoformat(), sub_dt.isoformat(), rev_dt.isoformat()


def _detect_engines(text: str) -> list[str]:
    return [name for name, pattern in _ENGINE_PATTERNS if pattern.search(text)]


def _detect_genres(text: str) -> list[str]:
    low = text.lower()
    scored = [
        (sum(low.count(kw) for kw in keywords), genre)
        for genre, keywords in _GENRE_KEYWORDS.items()
    ]
    scored = [(hits, g) for hits, g in scored if hits > 0]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [g for _, g in scored[:3]]


def _extract_projects_from_links(page: ScrapedPage) -> list[ParsedSubmissionCandidate]:
    seen_urls: set[str] = set()
    projects: list[ParsedSubmissionCandidate] = []
    engines = _detect_engines(page.text)
    default_engine = engines[0] if engines else "Custom / Unknown"
    default_genres = _detect_genres(page.text)

    for href, anchor in page.links:
        if href in seen_urls:
            continue
        parsed = urlparse(href)
        host = parsed.netloc.lower()
        path = parsed.path.strip("/")

        is_github_repo = host in ("github.com", "gitlab.com") and len(path.split("/")) == 2
        is_itch_game = (
            host.endswith(".itch.io")
            and host not in ("www.itch.io", "itch.io")
            and path
            and not path.startswith(("jam", "profile", "developers", "games"))
        )
        is_gamejolt = "gamejolt.com" in host and "/games/" in parsed.path

        if not (is_github_repo or is_itch_game or is_gamejolt):
            continue

        seen_urls.add(href)
        proj_title = (
            anchor if anchor and len(anchor) >= 2 else path.split("/")[-1].replace("-", " ").title()
        )
        team_name = host.split(".")[0] if is_itch_game else path.split("/")[0]
        projects.append(
            ParsedSubmissionCandidate(
                title=proj_title[:120],
                team_name=team_name[:50] or "Indie Team",
                engine=default_engine,
                genres=default_genres[:2],
                git_url=href if is_github_repo else "https://github.com/example/jam-game.git",
                build_url=href if (is_itch_game or is_gamejolt) else "",
                build_size_mb=80.0,
            )
        )
        if len(projects) >= 10:
            break
    return projects


def heuristic_extract(page: ScrapedPage) -> ParsedJamExtraction:
    """Zero-key deterministic parser extracting jam metadata from HTML/JSON-LD/text."""
    warnings: list[str] = []
    combined = f"{page.title}\n{page.description}\n{page.text}"

    title = re.sub(
        r"\s*[-|–—]\s*itch\.io\s*$", "", page.title or "Untitled Game Jam", flags=re.I
    ).strip()
    if len(title) < 3:
        title = "Imported Game Jam"

    start_iso: str | None = None
    sub_iso: str | None = None
    rev_iso: str | None = None
    description = page.description[:600]
    confidence = 0.55

    if page.json_ld_events:
        ev = page.json_ld_events[0]
        if ev.get("name"):
            title = str(ev["name"]).strip()[:100]
        if ev.get("description") and not description:
            description = str(ev["description"]).strip()[:600]
        start_iso = ev.get("startDate")
        sub_iso = ev.get("endDate")
        confidence = 0.78

    if not start_iso or not sub_iso:
        date_hits = _ISO_DATE_RE.findall(combined) + _MONTH_DATE_RE.findall(combined)
        parsed_dates = sorted(
            {d for d in (_parse_any_datetime(x) for x in date_hits) if d is not None}
        )
        if parsed_dates:
            start_iso = start_iso or parsed_dates[0].isoformat()
            if len(parsed_dates) >= 2:
                sub_iso = sub_iso or parsed_dates[1].isoformat()
            if len(parsed_dates) >= 3:
                rev_iso = rev_iso or parsed_dates[2].isoformat()
            confidence = max(confidence, 0.68)

    theme_match = _THEME_RE.search(combined)
    if theme_match:
        theme = theme_match.group(1).strip()
        confidence = min(0.92, confidence + 0.08)
    else:
        theme = "Open / TBD (уточніть тему після сканування)"
        warnings.append("Тему джему не виявлено явно — перевірте й відредагуйте поле Theme.")

    penalty_match = _PENALTY_RE.search(combined)
    penalty_pct = (
        max(0.0, min(100.0, float(penalty_match.group(1).lstrip("-")))) if penalty_match else 5.0
    )

    rules_lines = [
        ln
        for ln in page.text.splitlines()
        if any(
            kw in ln.lower()
            for kw in ("rule", "submit", "deadline", "team", "asset", "правил", "дедлайн")
        )
    ]
    prize_lines = [
        ln
        for ln in page.text.splitlines()
        if any(kw in ln.lower() for kw in ("prize", "award", "$", "reward", "приз", "нагород"))
    ]

    warnings.append(
        "Використано вбудований евристичний парсер (без LLM). "
        "Підключіть Ollama / LM Studio / llama.cpp / Basalt або Gemini для глибшого AI-аналізу."
    )

    return ParsedJamExtraction(
        title=title[:100],
        theme=theme[:200],
        description=description,
        rules_summary=" • ".join(rules_lines[:5])[:500],
        prize_info=" • ".join(prize_lines[:3])[:300],
        start_time_iso=start_iso,
        submission_deadline_iso=sub_iso,
        review_deadline_iso=rev_iso,
        penalty_per_hour_percent=penalty_pct,
        engines_mentioned=_detect_engines(combined),
        recommended_genres=_detect_genres(combined),
        confidence_score=round(confidence, 2),
        detected_projects=_extract_projects_from_links(page),
        warnings=warnings,
    )


def heuristic_extract_project(page: ScrapedPage) -> ParsedProjectExtraction:
    """Zero-key fallback extractor for auto-filling Submit Game from a project URL/text."""
    combined = f"{page.title}\n{page.description}\n{page.text}"
    title = re.sub(r"\s+by\s+.*$", "", page.title or "Untitled Game", flags=re.I)
    title = re.sub(r"\s*[-|–—]\s*(itch\.io|github|gamejolt).*$", "", title, flags=re.I).strip()

    engines = _detect_engines(combined)
    genres = _detect_genres(combined)

    git_url = page.url if any(h in page.url.lower() for h in ("github.com", "gitlab.com")) else None
    build_url = (
        page.url if any(h in page.url.lower() for h in ("itch.io", "gamejolt.com")) else None
    )
    for href, _ in page.links:
        low = href.lower()
        if not git_url and ("github.com/" in low or "gitlab.com/" in low):
            git_url = href
        if not build_url and (".itch.io/" in low or "gamejolt.com/games/" in low):
            build_url = href

    size_mb = None
    m_size = _SIZE_MB_RE.search(combined)
    if m_size:
        val = float(m_size.group(1))
        if 0.1 <= val <= 500.0:
            size_mb = val

    return ParsedProjectExtraction(
        title=title[:120] or "Untitled Game",
        engine=engines[0] if engines else "Custom",
        genres=genres,
        git_url=git_url,
        build_url=build_url,
        build_size_mb=size_mb,
        assets=[],
        summary=page.description[:280],
        confidence_score=0.68 if engines or genres else 0.52,
        warnings=["Заповнено евристичним парсером — перевірте Git URL та SHA-256 перед поданням."],
    )


def _build_llm_prompt(page: ScrapedPage) -> str:
    sample_links = "\n".join(f"- {anchor}: {href}" for href, anchor in page.links[:60])
    json_ld = json.dumps(page.json_ld_events[:3], ensure_ascii=False)[:2000]
    return (
        f"SOURCE URL: {page.url}\n"
        f"PAGE TITLE: {page.title}\n"
        f"META DESCRIPTION: {page.description}\n"
        f"JSON-LD EVENTS: {json_ld}\n"
        f"LINKS:\n{sample_links}\n\n"
        f"CLEAN PAGE TEXT:\n{page.text[:14000]}"
    )


def _build_project_prompt(page: ScrapedPage) -> str:
    sample_links = "\n".join(f"- {anchor}: {href}" for href, anchor in page.links[:40])
    return (
        f"SOURCE URL: {page.url}\n"
        f"TITLE: {page.title}\n"
        f"DESCRIPTION: {page.description}\n"
        f"LINKS:\n{sample_links}\n\n"
        f"PAGE TEXT:\n{page.text[:10000]}"
    )


def _normalize_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not cleaned:
        return "http://127.0.0.1:11434/v1"
    if not cleaned.endswith("/v1") and "/api/" not in cleaned and not cleaned.endswith("/openai"):
        # Avoid breaking explicit non-/v1 endpoints if user passed /api/v1
        return f"{cleaned}/v1"
    return cleaned


async def probe_llm_server(
    req: LLMProbeRequest,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Check whether a local/remote LLM server is reachable and list loaded models."""
    if req.provider == LLMProvider.HEURISTIC:
        return {
            "online": True,
            "latency_ms": 0.1,
            "models": ["builtin-heuristic-v1"],
            "endpoint_used": "local-in-process",
        }
    if req.provider == LLMProvider.GEMINI:
        has_key = bool(req.api_key or os.getenv("GEMINI_API_KEY"))
        return {
            "online": has_key,
            "latency_ms": 0.0,
            "models": ["gemini-4-hydrogen", "gemini-4-neon", "gemini-3.5-flash-lite"],
            "endpoint_used": "google-genai interactions API",
            "error": None if has_key else "Вкажіть GEMINI_API_KEY або вставте ключ у полі нижче.",
        }

    base = _normalize_base_url(req.base_url)
    headers: dict[str, str] = {"Accept": "application/json"}
    if req.api_key:
        headers["Authorization"] = f"Bearer {req.api_key}"

    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=6.0, transport=transport) as client:
            resp = await client.get(f"{base}/models", headers=headers)
            if resp.status_code == 200:
                payload = resp.json()
                models = [
                    str(m.get("id") or m.get("name"))
                    for m in payload.get("data", [])
                    if isinstance(m, dict) and (m.get("id") or m.get("name"))
                ]
                return {
                    "online": True,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "models": models,
                    "endpoint_used": f"{base}/models",
                }

            # Fallback probe specifically for native Ollama /api/tags
            root_host = base[:-3] if base.endswith("/v1") else base
            ollama_resp = await client.get(f"{root_host}/api/tags")
            if ollama_resp.status_code == 200:
                models = [
                    str(m.get("name"))
                    for m in ollama_resp.json().get("models", [])
                    if isinstance(m, dict) and m.get("name")
                ]
                return {
                    "online": True,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "models": models,
                    "endpoint_used": f"{root_host}/api/tags",
                }

            return {
                "online": False,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "models": [],
                "endpoint_used": f"{base}/models",
                "error": f"HTTP {resp.status_code}: {resp.text[:200]}",
            }
    except Exception as exc:
        return {
            "online": False,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "models": [],
            "endpoint_used": f"{base}/models",
            "error": str(exc),
        }


async def _call_openai_compat_structured(
    schema_cls: type[BaseModel],
    system_prompt: str,
    user_prompt: str,
    config: LLMConfig,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[BaseModel, str]:
    """Call any OpenAI-compatible local LLM with format downgrade + JSON-repair retry."""
    base = _normalize_base_url(config.base_url)
    url = f"{base}/chat/completions"
    model_name = config.model or "local-model"
    headers = {"Content-Type": "application/json"}
    api_key = config.api_key or os.getenv("OPENAI_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    schema_dict = schema_cls.model_json_schema()
    schema_str = json.dumps(schema_dict, ensure_ascii=False)
    messages: list[dict[str, str]] = [
        {"role": "system", "content": f"{system_prompt}\nJSON SCHEMA:\n{schema_str}"},
        {"role": "user", "content": user_prompt},
    ]

    # Try strict json_schema -> json_object -> plain text (best compat for llama.cpp/LM Studio/Ollama/Basalt)
    format_candidates: list[dict[str, Any] | None] = [
        {
            "type": "json_schema",
            "json_schema": {"name": schema_cls.__name__, "schema": schema_dict},
        },
        {"type": "json_object"},
        None,
    ]

    async with httpx.AsyncClient(timeout=config.timeout_sec, transport=transport) as client:
        raw_content = ""
        used_format: dict[str, Any] | None = None
        last_http_err: Exception | None = None

        for fmt in format_candidates:
            body: dict[str, Any] = {
                "model": model_name,
                "temperature": config.temperature,
                "messages": messages,
            }
            if fmt is not None:
                body["response_format"] = fmt
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code in (400, 422) and fmt is not None:
                last_http_err = httpx.HTTPStatusError(
                    f"Server rejected response_format={fmt.get('type')}",
                    request=resp.request,
                    response=resp,
                )
                continue
            resp.raise_for_status()
            data = resp.json()
            raw_content = data["choices"][0]["message"]["content"]
            used_format = fmt
            break
        else:
            if last_http_err:
                raise last_http_err
            raise RuntimeError("Локальна LLM не повернула відповідь.")

        cleaned = clean_and_extract_json(raw_content)
        try:
            return schema_cls.model_validate_json(cleaned), model_name
        except ValidationError as first_err:
            # One concise self-repair retry turn tailored for small local LLMs
            repair_messages = [
                *messages,
                {"role": "assistant", "content": raw_content[:4000]},
                {
                    "role": "user",
                    "content": (
                        "Your previous output failed JSON validation:\n"
                        f"{first_err.errors()[:4]}\n"
                        "Return ONLY the corrected raw JSON object matching the schema."
                    ),
                },
            ]
            repair_body: dict[str, Any] = {
                "model": model_name,
                "temperature": 0.0,
                "messages": repair_messages,
            }
            if used_format is not None:
                repair_body["response_format"] = used_format
            rep_resp = await client.post(url, headers=headers, json=repair_body)
            rep_resp.raise_for_status()
            rep_raw = rep_resp.json()["choices"][0]["message"]["content"]
            rep_cleaned = clean_and_extract_json(rep_raw)
            return schema_cls.model_validate_json(rep_cleaned), model_name


def parse_with_gemini(page: ScrapedPage, config: LLMConfig) -> tuple[ParsedJamExtraction, str]:
    """Extract jam metadata via Google Gemini Interactions API (current ``google-genai`` SDK)."""
    api_key = config.api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY не вказано.")

    from google import genai

    model_name = config.model or "gemini-4-hydrogen"
    client = genai.Client(api_key=api_key)
    interaction = client.interactions.create(
        model=model_name,
        input=f"{_JAM_SYSTEM_PROMPT}\n\n{_build_llm_prompt(page)}",
        response_format={
            "type": "text",
            "mime_type": "application/json",
            "schema": ParsedJamExtraction.model_json_schema(),
        },
    )
    if not interaction.output_text:
        raise RuntimeError("Gemini повернув порожню відповідь.")
    return ParsedJamExtraction.model_validate_json(interaction.output_text), model_name


async def parse_with_openai_compat(
    page: ScrapedPage,
    config: LLMConfig,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[ParsedJamExtraction, str]:
    """Extract jam metadata via Ollama, LM Studio, llama.cpp, Basalt, or OpenAI-compatible API."""
    model, name = await _call_openai_compat_structured(
        ParsedJamExtraction,
        _JAM_SYSTEM_PROMPT,
        _build_llm_prompt(page),
        config,
        transport=transport,
    )
    assert isinstance(model, ParsedJamExtraction)
    return model, name


async def parse_jam_page(
    page: ScrapedPage,
    config: LLMConfig | None = None,
    openai_transport: httpx.AsyncBaseTransport | None = None,
) -> ParsedJamResult:
    """Run the selected LLM provider (with safe fallback to heuristic) and normalize output."""
    cfg = config or LLMConfig()
    provider_used = "heuristic"
    model_used = "builtin-heuristic-v1"
    extraction: ParsedJamExtraction | None = None
    fallback_note: str | None = None

    has_gemini_key = bool(cfg.api_key or os.getenv("GEMINI_API_KEY"))
    try:
        if cfg.provider == LLMProvider.GEMINI or (
            cfg.provider == LLMProvider.AUTO and has_gemini_key
        ):
            extraction, model_used = parse_with_gemini(page, cfg)
            provider_used = "gemini"
        elif cfg.provider in _OPENAI_COMPAT_PROVIDERS or (
            cfg.provider == LLMProvider.AUTO and bool(os.getenv("OPENAI_API_KEY"))
        ):
            extraction, model_used = await parse_with_openai_compat(
                page, cfg, transport=openai_transport
            )
            provider_used = (
                cfg.provider.value if cfg.provider != LLMProvider.AUTO else "openai_compat"
            )
    except Exception as exc:
        fallback_note = (
            f"LLM-провайдер ({cfg.provider}) недоступний ({exc}); застосовано евристичний парсер."
        )

    if extraction is None:
        extraction = heuristic_extract(page)

    warnings = list(extraction.warnings)
    if fallback_note:
        warnings.insert(0, fallback_note)

    start_iso, sub_iso, rev_iso = _normalize_schedule(
        extraction.start_time_iso,
        extraction.submission_deadline_iso,
        extraction.review_deadline_iso,
        warnings,
    )
    genres = _normalize_genres(extraction.recommended_genres)
    cleaned_projects = [
        proj.model_copy(update={"genres": _normalize_genres(proj.genres)})
        for proj in extraction.detected_projects[:10]
    ]

    return ParsedJamResult(
        scan_id=f"scan-{uuid.uuid4().hex[:10]}",
        source_url=page.url or "pasted://raw-text",
        provider_used=provider_used,
        model_used=model_used,
        scraped_title=page.title[:200],
        scraped_excerpt=page.text[:450],
        links_found=len(page.links),
        title=extraction.title.strip()[:100] or "Imported Game Jam",
        theme=extraction.theme.strip()[:200] or "Open Theme",
        description=extraction.description.strip(),
        rules_summary=extraction.rules_summary.strip(),
        prize_info=extraction.prize_info.strip(),
        start_time=start_iso,
        submission_deadline=sub_iso,
        review_deadline=rev_iso,
        penalty_per_hour_percent=extraction.penalty_per_hour_percent,
        engines_mentioned=extraction.engines_mentioned[:8],
        recommended_genres=genres,
        confidence_score=extraction.confidence_score,
        detected_projects=cleaned_projects,
        warnings=warnings,
    )


async def parse_project_page(
    page: ScrapedPage,
    config: LLMConfig | None = None,
    openai_transport: httpx.AsyncBaseTransport | None = None,
) -> ParsedProjectResult:
    """Extract a single game submission from an itch.io / GitHub page to auto-fill Submit Game."""
    cfg = config or LLMConfig()
    provider_used = "heuristic"
    model_used = "builtin-heuristic-v1"
    extracted: ParsedProjectExtraction | None = None
    fallback_note: str | None = None

    has_gemini_key = bool(cfg.api_key or os.getenv("GEMINI_API_KEY"))
    try:
        if cfg.provider == LLMProvider.GEMINI or (
            cfg.provider == LLMProvider.AUTO and has_gemini_key
        ):
            from google import genai

            api_key = cfg.api_key or os.getenv("GEMINI_API_KEY")
            model_name = cfg.model or "gemini-4-hydrogen"
            client = genai.Client(api_key=api_key)
            inter = client.interactions.create(
                model=model_name,
                input=f"{_PROJECT_SYSTEM_PROMPT}\n\n{_build_project_prompt(page)}",
                response_format={
                    "type": "text",
                    "mime_type": "application/json",
                    "schema": ParsedProjectExtraction.model_json_schema(),
                },
            )
            extracted = ParsedProjectExtraction.model_validate_json(inter.output_text)
            provider_used, model_used = "gemini", model_name
        elif cfg.provider in _OPENAI_COMPAT_PROVIDERS or (
            cfg.provider == LLMProvider.AUTO and bool(os.getenv("OPENAI_API_KEY"))
        ):
            res, model_name = await _call_openai_compat_structured(
                ParsedProjectExtraction,
                _PROJECT_SYSTEM_PROMPT,
                _build_project_prompt(page),
                cfg,
                transport=openai_transport,
            )
            assert isinstance(res, ParsedProjectExtraction)
            extracted = res
            provider_used = (
                cfg.provider.value if cfg.provider != LLMProvider.AUTO else "openai_compat"
            )
            model_used = model_name
    except Exception as exc:
        fallback_note = f"LLM недоступна ({exc}); використано евристичний парсер."

    if extracted is None:
        extracted = heuristic_extract_project(page)

    warnings = list(extracted.warnings)
    if fallback_note:
        warnings.insert(0, fallback_note)

    return ParsedProjectResult(
        source_url=page.url or "pasted://project",
        provider_used=provider_used,
        model_used=model_used,
        title=extracted.title.strip()[:120] or "Untitled Game",
        engine=extracted.engine.strip()[:80] or "Custom",
        genres=_normalize_genres(extracted.genres),
        git_url=extracted.git_url or "",
        build_url=extracted.build_url or "",
        build_size_mb=min(500.0, max(1.0, extracted.build_size_mb or 50.0)),
        assets=extracted.assets[:12],
        summary=extracted.summary.strip(),
        confidence_score=extracted.confidence_score,
        warnings=warnings,
    )
