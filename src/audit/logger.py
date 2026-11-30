"""Immutable audit log module for tracking entity state mutations (REQ-NF-003)."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass(frozen=True)
class AuditEntry:
    """Immutable record of a single field-level change in a domain entity.

    Attributes:
        id: Monotonic sequence identifier.
        timestamp: UTC timestamp when the mutation was recorded.
        entity_type: Domain entity kind (e.g., ``Submission``).
        entity_id: Unique identifier of the modified entity.
        field_name: Name of the changed attribute.
        old_value: Previous value before the change.
        new_value: New value after the change.
        author_id: Identifier of the user or actor who initiated the change.
    """

    id: int
    timestamp: datetime
    entity_type: str
    entity_id: str
    field_name: str
    old_value: Any
    new_value: Any
    author_id: str


class AuditLogger:
    """Append-only in-memory audit log for submissions and checksums (AC-NF-003)."""

    def __init__(self):
        self._log: list[AuditEntry] = []
        self._next_id = 1

    def record_change(
        self,
        entity_type: str,
        entity_id: str,
        field_name: str,
        old_value: Any,
        new_value: Any,
        author_id: str,
    ) -> AuditEntry:
        """Append an immutable change entry to the audit log.

        Args:
            entity_type: Domain entity type name.
            entity_id: Target entity identifier.
            field_name: Name of the mutated field.
            old_value: Value prior to the update.
            new_value: Value after the update.
            author_id: Actor identifier performing the update.

        Returns:
            The newly created ``AuditEntry`` record.
        """
        entry = AuditEntry(
            id=self._next_id,
            timestamp=datetime.now(UTC),
            entity_type=entity_type,
            entity_id=entity_id,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            author_id=author_id,
        )
        self._log.append(entry)
        self._next_id += 1
        return entry

    def get_history(self, entity_id: str) -> list[AuditEntry]:
        """Return all audit entries recorded for a given entity ID.

        Args:
            entity_id: Target entity identifier.

        Returns:
            Chronological list of ``AuditEntry`` objects for ``entity_id``.
        """
        return [e for e in self._log if e.entity_id == entity_id]
