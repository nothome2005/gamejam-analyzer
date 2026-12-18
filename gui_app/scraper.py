"""Safe URL fetching and HTML content extraction for game jam pages."""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import httpx

MAX_RESPONSE_BYTES = 2 * 1024 * 1024  # 2 MB cap
REQUEST_TIMEOUT_SEC = 15.0
USER_AGENT = "GameJamAnalyzerStudio/1.0 (+https://github.com/nothome2005/gamejam-analyzer)"

_SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "head"}
_BLOCK_TAGS = {"p", "div", "section", "article", "li", "h1", "h2", "h3", "h4", "br", "tr", "td"}


class UnsafeURLError(ValueError):
    """Raised when a URL fails scheme or SSRF safety validation."""


@dataclass
class ScrapedPage:
    """Extracted metadata, clean text, structured JSON-LD, and links from a page."""

    url: str
    title: str = ""
    description: str = ""
    text: str = ""
    json_ld_events: list[dict] = field(default_factory=list)
    meta_tags: dict[str, str] = field(default_factory=dict)
    links: list[tuple[str, str]] = field(default_factory=list)  # (href, anchor_text)


class _JamHTMLParser(HTMLParser):
    """Lightweight stdlib HTML parser extracting text, metadata, JSON-LD, and links."""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.meta_tags: dict[str, str] = {}
        self.json_ld_raw: list[str] = []
        self.links: list[tuple[str, str]] = []

        self._skip_depth = 0
        self._in_title = False
        self._in_json_ld = False
        self._json_ld_buf: list[str] = []
        self._current_href: str | None = None
        self._current_anchor: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}

        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            key = (attr_map.get("property") or attr_map.get("name") or "").lower().strip()
            content = attr_map.get("content", "").strip()
            if key and content:
                self.meta_tags[key] = content
        elif tag == "script" and "ld+json" in attr_map.get("type", "").lower():
            self._in_json_ld = True
            self._json_ld_buf = []
        elif tag in _SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append("\n")

        if tag == "a" and self._skip_depth == 0:
            href = attr_map.get("href", "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:")):
                self._current_href = urljoin(self.base_url, href)
                self._current_anchor = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_json_ld:
            self._in_json_ld = False
            raw = "".join(self._json_ld_buf).strip()
            if raw:
                self.json_ld_raw.append(raw)
        elif tag in _SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag == "a" and self._current_href is not None:
            anchor = " ".join("".join(self._current_anchor).split())
            if len(self.links) < 250:
                self.links.append((self._current_href, anchor[:120]))
            self._current_href = None
            self._current_anchor = []
        elif tag in _BLOCK_TAGS and self._skip_depth == 0:
            self.text_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_json_ld:
            self._json_ld_buf.append(data)
            return
        if self._skip_depth > 0:
            return
        self.text_parts.append(data)
        if self._current_href is not None:
            self._current_anchor.append(data)


def validate_public_url(url: str, *, allow_private: bool = False) -> str:
    """Validate URL scheme and block private/loopback targets against SSRF."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise UnsafeURLError("Дозволено лише коректні URL зі схемою http:// або https://.")

    hostname = parsed.hostname.lower()
    if not allow_private:
        if hostname in ("localhost", "127.0.0.1", "::1", "0.0.0.0"):
            raise UnsafeURLError("Локальні адреси заблоковано з міркувань безпеки (SSRF).")
        try:
            addr = ipaddress.ip_address(hostname)
            if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_reserved:
                raise UnsafeURLError(f"Приватна IP-адреса ({addr}) заблокована (SSRF).")
        except ValueError:
            try:
                infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
                for info in infos:
                    resolved = ipaddress.ip_address(info[4][0])
                    if (
                        resolved.is_private
                        or resolved.is_loopback
                        or resolved.is_link_local
                        or resolved.is_reserved
                    ):
                        raise UnsafeURLError(
                            f"Домен '{hostname}' веде на приватну адресу ({resolved})."
                        )
            except socket.gaierror:
                # Let httpx report the network resolution error cleanly later.
                pass

    return cleaned


def parse_html_content(html_text: str, url: str = "") -> ScrapedPage:
    """Parse raw HTML into a clean ``ScrapedPage`` structure."""
    parser = _JamHTMLParser(url)
    parser.feed(html_text)

    title = (
        parser.meta_tags.get("og:title")
        or " ".join("".join(parser.title_parts).split())
        or parser.meta_tags.get("twitter:title", "")
    )
    description = (
        parser.meta_tags.get("og:description")
        or parser.meta_tags.get("description")
        or parser.meta_tags.get("twitter:description", "")
    )

    # Collapse excessive whitespace/newlines
    raw_lines = [" ".join(line.split()) for line in "".join(parser.text_parts).splitlines()]
    clean_lines = [ln for ln in raw_lines if ln]
    clean_text = "\n".join(clean_lines)
    clean_text = re.sub(r"\n{3,}", "\n\n", clean_text)

    events: list[dict] = []
    for raw in parser.json_ld_raw:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            continue
        items = loaded if isinstance(loaded, list) else [loaded]
        for item in items:
            if not isinstance(item, dict):
                continue
            graph = item.get("@graph")
            if isinstance(graph, list):
                items.extend(g for g in graph if isinstance(g, dict))
                continue
            t = str(item.get("@type", "")).lower()
            if "event" in t:
                events.append(item)

    return ScrapedPage(
        url=url,
        title=title.strip(),
        description=description.strip(),
        text=clean_text[:25000],
        json_ld_events=events,
        meta_tags=parser.meta_tags,
        links=parser.links,
    )


async def fetch_jam_page(
    url: str,
    *,
    allow_private: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ScrapedPage:
    """Fetch a game jam URL safely and return its cleaned ``ScrapedPage``."""
    safe_url = validate_public_url(url, allow_private=allow_private)
    async with httpx.AsyncClient(
        timeout=REQUEST_TIMEOUT_SEC,
        follow_redirects=True,
        max_redirects=5,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
        transport=transport,
    ) as client:
        response = await client.get(safe_url)
        response.raise_for_status()
        content = response.content[:MAX_RESPONSE_BYTES]
        encoding = response.encoding or "utf-8"
        text = content.decode(encoding, errors="replace")
        final_url = str(response.url)
        return parse_html_content(text, final_url)


_SUBPAGE_HINTS = ("/rules", "/entries", "/submissions", "/about", "/faq", "/prizes", "/judging")


async def fetch_jam_with_subpages(
    url: str,
    *,
    follow_subpages: bool = True,
    max_subpages: int = 2,
    allow_private: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
) -> ScrapedPage:
    """Fetch a jam page and optionally enrich it with up to 2 same-origin subpages.

    Follows links matching rules/entries/submissions/judging on the exact same host,
    giving small local LLMs far richer context without risking SSRF or crawl loops.
    """
    main_page = await fetch_jam_page(url, allow_private=allow_private, transport=transport)
    if not follow_subpages or max_subpages <= 0:
        return main_page

    origin_host = urlparse(main_page.url).netloc.lower()
    origin_path = urlparse(main_page.url).path.rstrip("/")
    visited = {main_page.url.rstrip("/")}
    candidates: list[str] = []

    for href, anchor in main_page.links:
        norm = href.split("#")[0].split("?")[0].rstrip("/")
        if norm in visited:
            continue
        parsed = urlparse(norm)
        if parsed.netloc.lower() != origin_host:
            continue
        if origin_path and not parsed.path.startswith(origin_path):
            continue
        low_path = parsed.path.lower()
        low_anchor = anchor.lower()
        if any(h in low_path for h in _SUBPAGE_HINTS) or any(
            k in low_anchor for k in ("rules", "entries", "submissions", "judging", "правил")
        ):
            visited.add(norm)
            candidates.append(norm)
        if len(candidates) >= max_subpages:
            break

    extra_sections: list[str] = []
    extra_links = list(main_page.links)
    seen_hrefs = {h for h, _ in extra_links}

    for sub_url in candidates:
        try:
            sub = await fetch_jam_page(sub_url, allow_private=allow_private, transport=transport)
        except Exception:
            continue
        extra_sections.append(f"\n\n--- SUBPAGE: {sub_url} ---\n{sub.text[:6000]}")
        for h, a in sub.links:
            if h not in seen_hrefs and len(extra_links) < 300:
                seen_hrefs.add(h)
                extra_links.append((h, a))

    if extra_sections:
        main_page.text = (main_page.text + "".join(extra_sections))[:28000]
        main_page.links = extra_links
    return main_page
