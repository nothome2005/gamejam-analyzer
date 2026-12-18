"""Multi-provider AI/LLM parser for extracting structured Game Jam data from web pages.

Supports:
1. Google Gemini (``google-genai`` Interactions API, ``gemini-4-hydrogen``) with strict JSON schema.
2. OpenAI-compatible / local Ollama endpoints (``POST {base_url}/chat/completions``).
3. Zero-key Smart Heuristic parser (automatic offline fallback so scanning always works).
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

import httpx

from .schemas import (
    VALID_GENRES,
    LLMConfig,
    LLMProvider,
    ParsedJamExtraction,
    ParsedJamResult,
    ParsedSubmissionCandidate,
    default_schedule,
)
from .scraper import ScrapedPage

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


def _parse_any_datetime(raw: str | None) -> datetime | None:
    """Best-effort parse of ISO or English month-name datetime into UTC."""
    if not raw:
        return None
    s = raw.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)
    except ValueError:
        pass

    cleaned = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.I)
    cleaned = re.sub(r"\s+at\s+", " ", cleaned, flags=re.I)
    cleaned = cleaned.replace(",", "")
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
    """Keep up to 3 valid genres matching the backend normative taxonomy."""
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
    """Ensure strict AC-F-001 ordering: start_time < submission_deadline < review_deadline."""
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
    found: list[str] = []
    for name, pattern in _ENGINE_PATTERNS:
        if pattern.search(text):
            found.append(name)
    return found


def _detect_genres(text: str) -> list[str]:
    low = text.lower()
    scored: list[tuple[int, str]] = []
    for genre, keywords in _GENRE_KEYWORDS.items():
        hits = sum(low.count(kw) for kw in keywords)
        if hits > 0:
            scored.append((hits, genre))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [g for _, g in scored[:3]]


def _extract_projects_from_links(page: ScrapedPage) -> list[ParsedSubmissionCandidate]:
    """Extract plausible game submissions / GitHub repos from page links."""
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

    title = page.title or "Untitled Game Jam"
    title = re.sub(r"\s*[-|–—]\s*itch\.io\s*$", "", title, flags=re.I).strip()
    if len(title) < 3:
        title = "Imported Game Jam"

    start_iso: str | None = None
    sub_iso: str | None = None
    rev_iso: str | None = None
    description = page.description[:600]
    confidence = 0.55

    # Prefer structured JSON-LD Event metadata when available
    if page.json_ld_events:
        ev = page.json_ld_events[0]
        if ev.get("name"):
            title = str(ev["name"]).strip()[:100]
        if ev.get("description") and not description:
            description = str(ev["description"]).strip()[:600]
        start_iso = ev.get("startDate")
        sub_iso = ev.get("endDate")
        confidence = 0.78

    # Fallback date extraction from body text
    if not start_iso or not sub_iso:
        iso_hits = _ISO_DATE_RE.findall(combined)
        month_hits = _MONTH_DATE_RE.findall(combined)
        date_hits = iso_hits + month_hits
        parsed_dates = [d for d in (_parse_any_datetime(x) for x in date_hits) if d is not None]
        parsed_dates = sorted(set(parsed_dates))
        if parsed_dates:
            start_iso = start_iso or parsed_dates[0].isoformat()
            if len(parsed_dates) >= 2:
                sub_iso = sub_iso or parsed_dates[1].isoformat()
            if len(parsed_dates) >= 3:
                rev_iso = rev_iso or parsed_dates[2].isoformat()
            confidence = max(confidence, 0.68)

    # Theme detection
    theme_match = _THEME_RE.search(combined)
    if theme_match:
        theme = theme_match.group(1).strip()
        confidence = min(0.92, confidence + 0.08)
    else:
        theme = "Open / TBD (уточніть тему після сканування)"
        warnings.append("Тему джему не виявлено явно — перевірте й відредагуйте поле Theme.")

    # Late penalty hint
    penalty_match = _PENALTY_RE.search(combined)
    penalty_pct = float(penalty_match.group(1).lstrip("-")) if penalty_match else 5.0
    penalty_pct = max(0.0, min(100.0, penalty_pct))

    # Rules snippet
    rules_lines = [
        ln
        for ln in page.text.splitlines()
        if any(
            kw in ln.lower()
            for kw in ("rule", "submit", "deadline", "team", "asset", "ai ", "правил", "дедлайн")
        )
    ]
    rules_summary = " • ".join(rules_lines[:5])[:500]

    # Prize snippet
    prize_lines = [
        ln
        for ln in page.text.splitlines()
        if any(kw in ln.lower() for kw in ("prize", "award", "$", "reward", "приз", "нагород"))
    ]
    prize_info = " • ".join(prize_lines[:3])[:300]

    engines = _detect_engines(combined)
    genres = _detect_genres(combined)
    projects = _extract_projects_from_links(page)

    warnings.append(
        "Використано вбудований евристичний парсер (без LLM-ключа). "
        "Додайте Gemini API key або підключіть Ollama для глибокого AI-аналізу."
    )

    return ParsedJamExtraction(
        title=title[:100],
        theme=theme[:200],
        description=description,
        rules_summary=rules_summary,
        prize_info=prize_info,
        start_time_iso=start_iso,
        submission_deadline_iso=sub_iso,
        review_deadline_iso=rev_iso,
        penalty_per_hour_percent=penalty_pct,
        engines_mentioned=engines,
        recommended_genres=genres,
        confidence_score=round(confidence, 2),
        detected_projects=projects,
        warnings=warnings,
    )


def _build_llm_prompt(page: ScrapedPage) -> str:
    """Build a concise structured extraction prompt referencing normative genres."""
    sample_links = "\n".join(f"- {anchor}: {href}" for href, anchor in page.links[:60])
    json_ld = json.dumps(page.json_ld_events[:3], ensure_ascii=False)[:2000]
    return (
        "You are a Game Jam Analyzer extraction agent. Extract structured game jam metadata "
        "from the webpage below. Output ONLY valid JSON conforming strictly to the schema.\n"
        f"Normative genres allowed (pick up to 3 only from this list): {', '.join(VALID_GENRES)}.\n"
        "Convert all found dates to ISO 8601 UTC (e.g. 2026-12-01T18:00:00+00:00). "
        "If a field is missing, return null or empty list and add a concise Ukrainian warning.\n"
        "If game submission links or GitHub/Itch.io repos appear in the links list, include up to 10 "
        "in detected_projects.\n\n"
        f"SOURCE URL: {page.url}\n"
        f"PAGE TITLE: {page.title}\n"
        f"META DESCRIPTION: {page.description}\n"
        f"JSON-LD EVENTS: {json_ld}\n"
        f"LINKS:\n{sample_links}\n\n"
        f"CLEAN PAGE TEXT:\n{page.text[:14000]}"
    )


def parse_with_gemini(page: ScrapedPage, config: LLMConfig) -> tuple[ParsedJamExtraction, str]:
    """Extract jam metadata via Google Gemini Interactions API (current ``google-genai`` SDK)."""
    api_key = config.api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY не вказано.")

    from google import genai  # Lazy import so heuristic mode needs zero optional deps

    model_name = config.model or "gemini-4-hydrogen"
    client = genai.Client(api_key=api_key)
    interaction = client.interactions.create(
        model=model_name,
        input=_build_llm_prompt(page),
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
    """Extract jam metadata via an OpenAI-compatible API (Ollama, LM Studio, OpenRouter, OpenAI)."""
    base = config.base_url.rstrip("/")
    url = f"{base}/chat/completions"
    model_name = config.model or "llama3.1"
    headers = {"Content-Type": "application/json"}
    api_key = config.api_key or os.getenv("OPENAI_API_KEY")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    schema_str = json.dumps(ParsedJamExtraction.model_json_schema(), ensure_ascii=False)
    body = {
        "model": model_name,
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "Extract game jam details into strict JSON matching this JSON Schema:\n"
                    f"{schema_str}"
                ),
            },
            {"role": "user", "content": _build_llm_prompt(page)},
        ],
    }

    async with httpx.AsyncClient(timeout=45.0, transport=transport) as client:
        resp = await client.post(url, headers=headers, json=body)
        resp.raise_for_status()
        data = resp.json()

    content = data["choices"][0]["message"]["content"]
    # Strip optional markdown code fences returned by some local models
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.I)
    return ParsedJamExtraction.model_validate_json(content), model_name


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

    def _has_gemini_key() -> bool:
        return bool(cfg.api_key or os.getenv("GEMINI_API_KEY"))

    def _has_openai_config() -> bool:
        return bool(
            cfg.api_key or os.getenv("OPENAI_API_KEY") or cfg.provider == LLMProvider.OPENAI_COMPAT
        )

    try:
        if cfg.provider == LLMProvider.GEMINI or (
            cfg.provider == LLMProvider.AUTO and _has_gemini_key()
        ):
            extraction, model_used = parse_with_gemini(page, cfg)
            provider_used = "gemini"
        elif cfg.provider == LLMProvider.OPENAI_COMPAT or (
            cfg.provider == LLMProvider.AUTO and _has_openai_config()
        ):
            extraction, model_used = await parse_with_openai_compat(
                page, cfg, transport=openai_transport
            )
            provider_used = "openai_compat"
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

    # Ensure detected projects also carry only valid genres
    cleaned_projects: list[ParsedSubmissionCandidate] = []
    for proj in extraction.detected_projects[:10]:
        cleaned_projects.append(proj.model_copy(update={"genres": _normalize_genres(proj.genres)}))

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
