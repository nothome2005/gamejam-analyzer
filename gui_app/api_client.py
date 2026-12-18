"""Async HTTP client wrapping the Game Jam Analyzer REST API (external or embedded ASGI)."""

from __future__ import annotations

import hashlib
from typing import Any

import httpx


class GameJamAPIClient:
    """Thin proxy client speaking OpenAPI 3.0.3 to the user's Game Jam Analyzer backend."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8000",
        *,
        embedded_app: Any | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.embedded_app = embedded_app
        self.use_embedded = embedded_app is not None

    def _client(self, role: str = "Organizer") -> httpx.AsyncClient:
        headers = {"X-User-Role": role, "Accept": "application/json"}
        if self.use_embedded and self.embedded_app is not None:
            transport = httpx.ASGITransport(app=self.embedded_app)
            return httpx.AsyncClient(
                transport=transport,
                base_url="http://embedded.local",
                headers=headers,
                timeout=15.0,
            )
        return httpx.AsyncClient(base_url=self.base_url, headers=headers, timeout=15.0)

    def configure(self, *, base_url: str | None = None, use_embedded: bool | None = None) -> None:
        """Update connection target at runtime from GUI settings."""
        if base_url is not None and base_url.strip():
            self.base_url = base_url.strip().rstrip("/")
        if use_embedded is not None and self.embedded_app is not None:
            self.use_embedded = use_embedded

    async def request(
        self,
        method: str,
        path: str,
        *,
        role: str = "Guest",
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[int, Any, float]:
        """Forward an HTTP request to the upstream REST API and return (status, payload, ms)."""
        import time

        t0 = time.perf_counter()
        async with self._client(role=role) as client:
            resp = await client.request(method, path, params=params, json=json_body)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

        if resp.status_code == 204 or not resp.content:
            return resp.status_code, None, elapsed_ms
        try:
            payload = resp.json()
        except Exception:
            payload = {"raw": resp.text}
        return resp.status_code, payload, elapsed_ms

    @staticmethod
    def placeholder_sha256(seed_text: str) -> str:
        """Generate a deterministic 64-char SHA-256 hex digest for imported link placeholders."""
        return hashlib.sha256(seed_text.encode("utf-8")).hexdigest()
