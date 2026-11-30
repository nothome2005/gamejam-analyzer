"""Jury evaluation service enforcing score bounds and conflict-of-interest rules (REQ-F-007)."""

import uuid

from .models import Evaluation, EvaluationCreate


class EvaluationError(ValueError):
    """Raised when an evaluation violates score range [1, 5] or conflict-of-interest rules."""


class EvaluationService:
    """Manages judge evaluations and enforces 5-point scale invariants."""

    def __init__(self):
        self._evaluations: dict[str, Evaluation] = {}

    def submit_evaluation(
        self,
        payload: EvaluationCreate,
        judge_team_id: str | None = None,
        submission_team_id: str | None = None,
    ) -> Evaluation:
        """Record a judge evaluation (AC-F-007, BDD-SC-005).

        Validates that all five criterion scores are integers in ``[1, 5]`` and
        prevents a judge from evaluating their own team's submission.

        Args:
            payload: Evaluation input data.
            judge_team_id: Optional team ID of the judge for conflict checking.
            submission_team_id: Optional team ID of the evaluated submission.

        Returns:
            Newly created ``Evaluation`` record.

        Raises:
            EvaluationError: If judge and submission belong to the same team or any
                score is outside ``[1, 5]``.
        """
        if judge_team_id and submission_team_id and judge_team_id == submission_team_id:
            raise EvaluationError("Суддя не може оцінювати проєкт власної команди")

        for name, score in [
            ("gameplay", payload.gameplay),
            ("theme_relevance", payload.theme_relevance),
            ("graphics", payload.graphics),
            ("audio", payload.audio),
            ("code_quality", payload.code_quality),
        ]:
            if not isinstance(score, int) or score < 1 or score > 5:
                raise EvaluationError(f"Оцінка за {name} повинна бути цілим числом від 1 до 5")

        eval_id = f"eval-{uuid.uuid4().hex[:8]}"
        ev = Evaluation(
            id=eval_id,
            judge_id=payload.judge_id,
            submission_id=payload.submission_id,
            gameplay=payload.gameplay,
            theme_relevance=payload.theme_relevance,
            graphics=payload.graphics,
            audio=payload.audio,
            code_quality=payload.code_quality,
            comment=payload.comment,
        )
        self._evaluations[eval_id] = ev
        return ev

    def get_evaluations_for_submission(self, submission_id: str) -> list[Evaluation]:
        """Return all evaluations recorded for a specific submission ID."""
        return [e for e in self._evaluations.values() if e.submission_id == submission_id]
