"""
Submissions & Audit Verification Router (REQ-F-003, REQ-F-004, REQ-F-005, POS-04, POS-05, NEG-01, NEG-02).
"""

import re
from datetime import UTC, datetime

from fastapi import APIRouter, Header, status
from pydantic import BaseModel, Field

from src.api.errors import ProblemDetailsException
from src.api.middleware import log_system_event
from src.api.serializers import serialize_submission
from src.api.state import services
from src.jams.models import JamStatus
from src.submissions.models import SubmissionCreate
from src.submissions.validators import VALID_GENRES

router = APIRouter(tags=["Submissions"])

SHA256_PATTERN = re.compile(r"^[a-fA-F0-9]{64}$")


def _assert_valid_genres(genres: list[str] | None) -> list[str]:
    """Централізована валідація переліку жанрів за нормативною таксономією (DRY)."""
    if not genres:
        return []
    if len(genres) > 3:
        raise ProblemDetailsException(
            status=422,
            title="Unprocessable Entity",
            detail="Проєкт може містити не більше 3 жанрів.",
            invalid_params=[
                {"name": "genres", "reason": "Кількість жанрів повинна бути від 1 до 3."}
            ],
        )
    invalid_g = [g for g in genres if g not in VALID_GENRES]
    if invalid_g:
        raise ProblemDetailsException(
            status=422,
            title="Unprocessable Entity",
            detail=f"Невідомі ігрові жанри: {invalid_g}. Дозволені: {sorted(list(VALID_GENRES))}.",
            invalid_params=[{"name": "genres", "reason": f"Невідомі жанри: {invalid_g}"}],
        )
    return genres


class SubmissionCreateDTO(BaseModel):
    """Request DTO for submitting a game project to a jam."""

    team_id: str
    project_name: str | None = None
    title: str | None = None
    git_url: str
    commit_hash: str
    sha256_checksum: str
    build_size_mb: float
    engine: str
    build_url: str | None = "https://builds.gamejam.local/download"
    third_party_assets: list[str] | None = Field(default_factory=list)
    asset_inventory: list[str] | None = None
    genres: list[str] | None = Field(default_factory=list)


class SubmissionUpdateDTO(BaseModel):
    """Request DTO for partially updating an existing project submission."""

    title: str | None = None
    project_name: str | None = None
    genres: list[str] | None = None
    build_url: str | None = None
    git_url: str | None = None
    commit_hash: str | None = None
    sha256_checksum: str | None = None
    build_size_mb: float | None = None
    third_party_assets: list[str] | None = None
    asset_inventory: list[str] | None = None


class VerifyHashDTO(BaseModel):
    """Request DTO for verifying a submission's SHA-256 release checksum."""

    provided_sha256: str


@router.post(
    "/jams/{jam_id}/submissions",
    status_code=status.HTTP_201_CREATED,
    summary="Подання проєкту (REQ-F-003, REQ-F-004)",
)
def submit_project(jam_id: str, payload: SubmissionCreateDTO):
    """Submit a game project with SHA-256, build limit, genre, and soft-deadline checks."""
    jam = services.jam_service.get_jam(jam_id)
    if not jam:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Джем '{jam_id}' не знайдено."
        )

    proj_name = payload.project_name or payload.title or "Untitled Jam Project"

    # Валідація SHA-256 (NEG-01: рівно 64 hex символи)
    if not SHA256_PATTERN.match(payload.sha256_checksum.strip()):
        raise ProblemDetailsException(
            status=422,
            title="Unprocessable Entity",
            detail="Поле 'sha256_checksum' повинно містити рівно 64 шістнадцяткові символи (SHA-256).",
            invalid_params=[
                {
                    "name": "sha256_checksum",
                    "reason": "Значення не відповідає регулярному виразу ^[a-fA-F0-9]{64}$",
                }
            ],
        )

    # Валідація розміру білда (NEG-02: ліміт 500 МБ)
    if payload.build_size_mb > 500.0:
        raise ProblemDetailsException(
            status=422,
            title="Unprocessable Entity",
            detail=f"Розмір білда ({payload.build_size_mb} МБ) перевищує допустимий ліміт джему (500 МБ).",
            invalid_params=[{"name": "build_size_mb", "reason": "build_size_mb must be <= 500.0"}],
        )

    # Валідація жанрів (REQ-F-011, AC-F-011.1, AC-F-011.2, NEG-GENRE-01, NEG-GENRE-02)
    genres_list = _assert_valid_genres(payload.genres)

    assets = payload.third_party_assets or payload.asset_inventory or []

    domain_create = SubmissionCreate(
        jam_id=jam_id,
        team_id=payload.team_id,
        title=proj_name,
        engine=payload.engine,
        git_url=payload.git_url,
        commit_hash=payload.commit_hash,
        sha256_checksum=payload.sha256_checksum.lower(),
        build_url=payload.build_url or "https://builds.gamejam.local/download",
        build_size_mb=payload.build_size_mb,
        asset_inventory=assets,
        genres=genres_list,
    )

    submission = services.submission_service.submit_project(
        payload=domain_create,
        submission_deadline=jam.submission_deadline,
        review_deadline=jam.review_deadline,
        penalty_per_hour_percent=jam.penalty_per_hour_percent,
    )

    # Аудит фіксації хешу та розміру білда (AC-NF-003)
    services.audit_logger.record_change(
        entity_type="Submission",
        entity_id=submission.id,
        field_name="sha256_checksum",
        old_value=None,
        new_value=submission.sha256_checksum,
        author_id=payload.team_id,
    )

    services.catalog_service._submissions.append(submission)

    log_system_event(
        "PROJECT_SUBMITTED",
        {
            "submission_id": submission.id,
            "jam_id": jam_id,
            "team_id": payload.team_id,
            "is_late": submission.is_late,
            "penalty_points": submission.penalty_points,
        },
    )

    return serialize_submission(submission)


@router.get("/jams/{jam_id}/submissions", summary="Список робіт джему")
def get_jam_submissions(
    jam_id: str, x_user_role: str | None = Header("Guest", alias="X-User-Role")
):
    """List submissions for ``jam_id``, blocking non-jury access during Under Review."""
    jam = services.jam_service.get_jam(jam_id)
    if not jam:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Джем '{jam_id}' не знайдено."
        )

    if jam.status == JamStatus.UNDER_REVIEW and x_user_role not in ("Judge", "Organizer", "Admin"):
        raise ProblemDetailsException(
            status=403,
            title="Forbidden",
            detail="Доступ до списку робіт закрито під час активного етапу суддівства Under Review.",
        )

    subs = services.submission_service.list_submissions_by_jam(jam_id)
    return [serialize_submission(s) for s in subs]


@router.get("/submissions/{submission_id}", summary="Картка сабмішну")
def get_submission(
    submission_id: str, x_user_role: str | None = Header("Guest", alias="X-User-Role")
):
    """Retrieve a single submission by ID, enforcing Under Review RBAC isolation."""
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
                detail="Доступ до матеріалів проєкту обмежено на час закритого суддівства (Under Review).",
            )

    return serialize_submission(sub)


@router.put("/submissions/{submission_id}", summary="Оновлення сабмішну та жанрів (AC-F-011.3)")
def update_submission(submission_id: str, payload: SubmissionUpdateDTO):
    """Partially update submission metadata, genres, or audit fields."""
    sub = services.submission_service.get_submission(submission_id)
    if not sub:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Сабмішн '{submission_id}' не знайдено."
        )

    valid_genres = _assert_valid_genres(payload.genres) if payload.genres is not None else None

    updated_sub = services.submission_service.update_submission(
        submission_id=submission_id,
        title=payload.title or payload.project_name,
        genres=valid_genres,
        build_url=payload.build_url,
        git_url=payload.git_url,
        commit_hash=payload.commit_hash,
        sha256_checksum=payload.sha256_checksum,
        build_size_mb=payload.build_size_mb,
    )

    log_system_event("PROJECT_UPDATED", {"submission_id": sub.id, "genres": updated_sub.genres})

    return serialize_submission(updated_sub)


@router.post(
    "/submissions/{submission_id}/verify-hash", summary="Верифікація цілісності білда за SHA-256"
)
def verify_submission_hash(submission_id: str, payload: VerifyHashDTO):
    """Compare a provided SHA-256 checksum against the stored submission checksum."""
    sub = services.submission_service.get_submission(submission_id)
    if not sub:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Сабмішн '{submission_id}' не знайдено."
        )

    provided = payload.provided_sha256.strip().lower()
    stored = sub.sha256_checksum.strip().lower()
    is_valid = provided == stored

    log_system_event(
        "CHECKSUM_VERIFIED",
        {"submission_id": sub.id, "is_valid": is_valid, "provided": provided, "stored": stored},
    )

    return {
        "submission_id": sub.id,
        "is_valid": is_valid,
        "git_commit_verified": is_valid,
        "expected_sha256": stored,
        "provided_sha256": provided,
        "timestamp": datetime.now(UTC).isoformat(),
    }
