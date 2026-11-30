"""Client-side form draft persistence helper (REQ-NF-004)."""

import json
from typing import Any


class DraftStorage:
    """Simulates frontend client-side draft auto-save and restoration (AC-NF-004)."""

    def __init__(self):
        self._storage: dict[str, str] = {}

    def save_draft(self, form_key: str, data: dict[str, Any]) -> None:
        """Serialize and store a form draft under ``form_key``."""
        self._storage[form_key] = json.dumps(data)

    def restore_draft(self, form_key: str) -> dict[str, Any] | None:
        """Deserialize and return a stored draft, or ``None`` if absent."""
        raw = self._storage.get(form_key)
        return json.loads(raw) if raw else None

    def clear_draft(self, form_key: str) -> None:
        """Remove a stored draft for ``form_key`` if it exists."""
        self._storage.pop(form_key, None)
