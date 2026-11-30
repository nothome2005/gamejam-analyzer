"""Domain models for game submissions and lifecycle statuses (REQ-F-003, REQ-F-006, REQ-F-011)."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class SubmissionStatus(StrEnum):
    """Lifecycle states of a project submission."""

    DRAFT = "Draft"
    SUBMITTED = "Submitted"
    UNDER_REVIEW = "Under Review"
    COMPLETED = "Completed"


@dataclass
class SubmissionCreate:
    """Input payload for creating a project submission."""

    jam_id: str
    team_id: str
    title: str
    engine: str
    git_url: str
    commit_hash: str
    sha256_checksum: str
    build_url: str
    build_size_mb: float
    asset_inventory: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)


@dataclass
class Submission:
    """Persisted project submission entity with audit and soft-deadline metadata."""

    id: str
    jam_id: str
    team_id: str
    title: str
    engine: str
    git_url: str
    commit_hash: str
    sha256_checksum: str
    build_url: str
    build_size_mb: float
    asset_inventory: list[str]
    genres: list[str] = field(default_factory=list)
    status: SubmissionStatus = SubmissionStatus.SUBMITTED
    submitted_at: datetime | None = None
    is_late: bool = False
    late_minutes: int = 0
    penalty_points: float = 0.0
