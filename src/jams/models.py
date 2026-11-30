"""Domain models for Game Jam lifecycle and configuration (REQ-F-001)."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class JamStatus(StrEnum):
    """Lifecycle states of a Game Jam event."""

    CREATED = "Created"
    ACTIVE = "Active"
    UNDER_REVIEW = "Under Review"
    COMPLETED = "Completed"


@dataclass
class JamCreate:
    """Input payload for creating a new Game Jam."""

    title: str
    theme: str
    start_time: datetime
    submission_deadline: datetime
    review_deadline: datetime
    penalty_per_hour_percent: float = 5.0


@dataclass
class Jam:
    """Persisted Game Jam entity with schedule and penalty policy."""

    id: str
    title: str
    theme: str
    start_time: datetime
    submission_deadline: datetime
    review_deadline: datetime
    status: JamStatus = JamStatus.CREATED
    penalty_per_hour_percent: float = 5.0
