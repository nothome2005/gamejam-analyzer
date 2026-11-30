"""Project submission service coordinating validation, Soft Deadline, and genre taxonomy."""

import uuid
from datetime import UTC, datetime

from .deadline_service import DeadlineService
from .models import Submission, SubmissionCreate, SubmissionStatus
from .validators import (
    SubmissionValidationError,
    validate_genres,
    validate_git_url,
    validate_sha256_hash,
)


class SubmissionService:
    """Manages creation, updates, and retrieval of project submissions."""

    def __init__(self):
        self._submissions: dict[str, Submission] = {}

    def submit_project(
        self,
        payload: SubmissionCreate,
        submission_deadline: datetime,
        review_deadline: datetime,
        submitted_at: datetime | None = None,
        penalty_per_hour_percent: float = 5.0,
    ) -> Submission:
        """Validate and register a new project submission (AC-F-003..005, AC-F-011).

        Args:
            payload: Submission creation DTO.
            submission_deadline: Jam soft deadline (UTC).
            review_deadline: Jam hard cutoff deadline (UTC).
            submitted_at: Optional override timestamp (defaults to current UTC time).
            penalty_per_hour_percent: Late penalty percentage per started hour.

        Returns:
            Persisted ``Submission`` entity with computed soft-deadline fields.

        Raises:
            SubmissionValidationError: If SHA-256, Git URL, build size (>500 MB), or genres fail.
            DeadlineExceededError: If ``submitted_at > review_deadline``.
        """
        if submitted_at is None:
            submitted_at = datetime.now(UTC)

        # 1. Validate SHA-256 (AC-F-003, BDD-SC-003)
        valid_checksum = validate_sha256_hash(payload.sha256_checksum)

        # 2. Validate Git URL
        valid_git_url = validate_git_url(payload.git_url)

        # 3. Validate Build size limit <= 500 MB (AC-F-004, BDD-SC-006)
        if payload.build_size_mb > 500.0:
            raise SubmissionValidationError(
                f"Розмір білда ({payload.build_size_mb} МБ) перевищує допустимий ліміт джему (500 МБ)"
            )

        # 4. Soft Deadline evaluation (AC-F-005, BDD-SC-002)
        deadline_result = DeadlineService.evaluate_submission_time(
            submitted_at=submitted_at,
            submission_deadline=submission_deadline,
            review_deadline=review_deadline,
            penalty_per_hour_percent=penalty_per_hour_percent,
        )

        # 5. Validate Genres taxonomy (REQ-F-011, AC-F-011.1, AC-F-011.2)
        valid_genres = validate_genres(payload.genres)

        sub_id = f"sub-{uuid.uuid4().hex[:8]}"
        submission = Submission(
            id=sub_id,
            jam_id=payload.jam_id,
            team_id=payload.team_id,
            title=payload.title,
            engine=payload.engine,
            git_url=valid_git_url,
            commit_hash=payload.commit_hash,
            sha256_checksum=valid_checksum,
            build_url=payload.build_url,
            build_size_mb=payload.build_size_mb,
            asset_inventory=payload.asset_inventory,
            genres=valid_genres,
            status=SubmissionStatus.SUBMITTED,
            submitted_at=submitted_at,
            is_late=deadline_result.is_late,
            late_minutes=deadline_result.late_minutes,
            penalty_points=deadline_result.penalty_points,
        )
        self._submissions[sub_id] = submission
        return submission

    def update_submission(
        self,
        submission_id: str,
        title: str | None = None,
        genres: list[str] | None = None,
        build_url: str | None = None,
        git_url: str | None = None,
        commit_hash: str | None = None,
        sha256_checksum: str | None = None,
        build_size_mb: float | None = None,
    ) -> Submission:
        """Partially update an existing submission with full re-validation of changed fields."""
        sub = self._submissions.get(submission_id)
        if not sub:
            raise SubmissionValidationError(f"Сабмішн '{submission_id}' не знайдено.")

        if title is not None:
            sub.title = title
        if genres is not None:
            sub.genres = validate_genres(genres)
        if build_url is not None:
            sub.build_url = build_url
        if git_url is not None:
            sub.git_url = validate_git_url(git_url)
        if commit_hash is not None:
            sub.commit_hash = commit_hash
        if sha256_checksum is not None:
            sub.sha256_checksum = validate_sha256_hash(sha256_checksum)
        if build_size_mb is not None:
            if build_size_mb > 500.0:
                raise SubmissionValidationError(
                    f"Розмір білда ({build_size_mb} МБ) перевищує 500 МБ."
                )
            sub.build_size_mb = build_size_mb

        return sub

    def get_submission(self, submission_id: str) -> Submission | None:
        """Return a submission by its unique identifier, or ``None`` if absent."""
        return self._submissions.get(submission_id)

    def list_submissions_by_jam(self, jam_id: str) -> list[Submission]:
        """Return all submissions belonging to ``jam_id``."""
        return [s for s in self._submissions.values() if s.jam_id == jam_id]
