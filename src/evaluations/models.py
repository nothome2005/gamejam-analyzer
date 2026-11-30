"""Domain models for multi-criteria jury evaluations (REQ-F-007)."""

from dataclasses import dataclass


@dataclass
class EvaluationCreate:
    """Input payload for submitting a judge evaluation."""

    judge_id: str
    submission_id: str
    gameplay: int
    theme_relevance: int
    graphics: int
    audio: int
    code_quality: int
    comment: str | None = None


@dataclass
class Evaluation:
    """Persisted judge evaluation entity with 5-criteria scores (1-5)."""

    id: str
    judge_id: str
    submission_id: str
    gameplay: int
    theme_relevance: int
    graphics: int
    audio: int
    code_quality: int
    comment: str | None = None

    @property
    def average_score(self) -> float:
        """Compute unweighted arithmetic mean across all 5 evaluation criteria."""
        return (
            self.gameplay + self.theme_relevance + self.graphics + self.audio + self.code_quality
        ) / 5.0
