"""
Evaluations & Jury Scoring Router (REQ-F-006, REQ-F-007, REQ-NF-002, POS-06, NEG-03, NEG-04).
"""

from fastapi import APIRouter, Header, status
from pydantic import BaseModel

from src.api.errors import ProblemDetailsException
from src.api.middleware import log_system_event
from src.api.serializers import serialize_evaluation
from src.api.state import services
from src.evaluations.models import EvaluationCreate
from src.jams.models import JamStatus

router = APIRouter(tags=["Evaluations"])


class EvaluationCreateDTO(BaseModel):
    """Request DTO for submitting a judge evaluation (5-point scale)."""

    judge_id: str
    gameplay_score: int | None = None
    theme_score: int | None = None
    originality_score: int | None = None
    visual_score: int | None = None
    audio_score: int | None = None
    gameplay: int | None = None
    theme_relevance: int | None = None
    graphics: int | None = None
    code_quality: int | None = 4
    feedback_comment: str | None = None
    comment: str | None = None


@router.post(
    "/submissions/{submission_id}/evaluations",
    status_code=status.HTTP_201_CREATED,
    summary="Оцінювання проєкту суддею (REQ-F-007)",
)
def submit_evaluation(submission_id: str, payload: EvaluationCreateDTO):
    """Record a judge evaluation for a submission after validating 1-5 score bounds (AC-F-007)."""
    sub = services.submission_service.get_submission(submission_id)
    if not sub:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Сабмішн '{submission_id}' не знайдено."
        )

    gp = payload.gameplay_score if payload.gameplay_score is not None else payload.gameplay
    th = payload.theme_score if payload.theme_score is not None else payload.theme_relevance
    orig = payload.originality_score if payload.originality_score is not None else 4
    vis = (
        payload.visual_score
        if payload.visual_score is not None
        else (payload.graphics if payload.graphics is not None else 4)
    )
    aud = (
        payload.audio_score
        if payload.audio_score is not None
        else (payload.audio if payload.audio is not None else 4)
    )
    code = payload.code_quality if payload.code_quality is not None else 4
    cmt = payload.feedback_comment or payload.comment or ""

    # Валідація шкали 1-5 (NEG-03)
    for name, val in [
        ("gameplay_score", gp),
        ("theme_score", th),
        ("originality_score", orig),
        ("visual_score", vis),
        ("audio_score", aud),
    ]:
        if val is None or not (1 <= val <= 5):
            raise ProblemDetailsException(
                status=422,
                title="Unprocessable Entity",
                detail=f"Бал за критерієм '{name}' повинен бути в діапазоні від 1 до 5 (отримано {val}).",
                invalid_params=[{"name": name, "reason": f"{name} must be between 1 and 5"}],
            )

    domain_eval = EvaluationCreate(
        judge_id=payload.judge_id,
        submission_id=submission_id,
        gameplay=gp,
        theme_relevance=th,
        graphics=vis,
        audio=aud,
        code_quality=code,
        comment=cmt,
    )

    ev = services.evaluation_service.submit_evaluation(domain_eval)
    log_system_event(
        "EVALUATION_SUBMITTED",
        {
            "evaluation_id": ev.id,
            "submission_id": submission_id,
            "judge_id": ev.judge_id,
            "average_score": ev.average_score,
        },
    )
    return serialize_evaluation(ev)


@router.get(
    "/submissions/{submission_id}/evaluations",
    summary="Список оцінок роботи (ізольовано в Under Review)",
)
def get_evaluations(
    submission_id: str, x_user_role: str | None = Header("Guest", alias="X-User-Role")
):
    """List evaluations for a submission, enforcing RBAC isolation during Under Review (AC-F-006)."""
    sub = services.submission_service.get_submission(submission_id)
    if not sub:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Сабмішн '{submission_id}' не знайдено."
        )

    jam = services.jam_service.get_jam(sub.jam_id)
    if jam and jam.status == JamStatus.UNDER_REVIEW:
        if x_user_role not in ("Judge", "Organizer", "Admin"):
            raise ProblemDetailsException(
                status=403,
                title="Forbidden",
                detail="Доступ до суддівських оцінок заблоковано на час активної експертизи (Under Review).",
            )

    evals = services.evaluation_service.get_evaluations_for_submission(submission_id)
    return [serialize_evaluation(e) for e in evals]
