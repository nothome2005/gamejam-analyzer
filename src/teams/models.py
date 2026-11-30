"""Domain models for jam participants and teams (REQ-F-002)."""

from dataclasses import dataclass, field


@dataclass
class Participant:
    """Registered jam participant with a declared specialization."""

    user_id: str
    username: str
    specialization: str  # e.g. "Gameplay Programmer", "2D Artist"


@dataclass
class Team:
    """Team participating in a specific jam under a captain's leadership."""

    id: str
    name: str
    jam_id: str
    captain_id: str
    members: list[Participant] = field(default_factory=list)
