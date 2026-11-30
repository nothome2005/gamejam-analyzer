"""Soft Deadline evaluation and late penalty calculation service (REQ-F-005)."""

import math
from dataclasses import dataclass
from datetime import datetime


class DeadlineExceededError(ValueError):
    """Raised when submission is attempted after review period closed."""


@dataclass
class DeadlineResult:
    """Outcome of evaluating a submission timestamp against jam deadlines."""

    is_late: bool
    late_minutes: int
    penalty_points: float


class DeadlineService:
    """Stateless service implementing the Soft Deadline policy (AC-F-005, BDD-SC-002)."""

    @staticmethod
    def evaluate_submission_time(
        submitted_at: datetime,
        submission_deadline: datetime,
        review_deadline: datetime,
        penalty_per_hour_percent: float = 5.0,
    ) -> DeadlineResult:
        """Evaluate submission timestamp against soft and hard deadlines (AC-F-005).

        Args:
            submitted_at: UTC timestamp when the submission was sent.
            submission_deadline: Soft deadline UTC timestamp.
            review_deadline: Hard cutoff UTC timestamp after which submissions are rejected.
            penalty_per_hour_percent: Percentage penalty applied per started late hour.

        Returns:
            ``DeadlineResult`` with ``is_late``, ``late_minutes``, and ``penalty_points``.

        Raises:
            DeadlineExceededError: If ``submitted_at > review_deadline``.
        """
        if submitted_at > review_deadline:
            raise DeadlineExceededError(
                "Прийом робіт остаточно завершено. Період суддівства закрито."
            )

        if submitted_at <= submission_deadline:
            return DeadlineResult(is_late=False, late_minutes=0, penalty_points=0.0)

        # Soft deadline triggered
        delta = submitted_at - submission_deadline
        late_minutes = int(delta.total_seconds() // 60)
        late_hours = math.ceil(late_minutes / 60.0)

        # Penalty: penalty_per_hour_percent * late_hours (scaled to points or percent)
        penalty_points = round(late_hours * (penalty_per_hour_percent / 100.0) * 5.0, 2)

        return DeadlineResult(
            is_late=True, late_minutes=late_minutes, penalty_points=penalty_points
        )
