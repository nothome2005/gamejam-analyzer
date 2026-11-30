"""Role-Based Access Control (RBAC) helpers for Under Review isolation (REQ-F-006, REQ-NF-002)."""

from enum import StrEnum


class Role(StrEnum):
    """System actor roles defined in SRS Section 3.1."""

    GUEST = "Guest"
    PARTICIPANT = "Participant"
    JUDGE = "Judge"
    ORGANIZER = "Organizer"


class AccessDeniedError(PermissionError):
    """Raised when an actor lacks permission to view a protected resource (HTTP 403)."""


def check_submission_access(
    user_role: Role, submission_status: str, is_own_team: bool = False
) -> bool:
    """Guard confidential submission data during the ``Under Review`` stage (AC-F-006, REQ-NF-002).

    Args:
        user_role: Role of the requesting actor.
        submission_status: Current lifecycle status of the submission.
        is_own_team: Whether the requester belongs to the submitting team.

    Returns:
        True if access is permitted.

    Raises:
        AccessDeniedError: If ``submission_status == "Under Review"`` and the actor is
            neither a Judge/Organizer nor a member of the submitting team.
    """
    if submission_status == "Under Review":
        if user_role not in (Role.JUDGE, Role.ORGANIZER) and not is_own_team:
            raise AccessDeniedError(
                "HTTP 403 Forbidden: Доступ до коду та оцінок закрито на час суддівства"
            )
    return True
