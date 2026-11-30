"""
Analytics Router (REQ-F-009, POS-08).
"""

from fastapi import APIRouter

from src.analytics.engines import aggregate_engine_stats
from src.analytics.genres import aggregate_genre_stats
from src.api.errors import ProblemDetailsException
from src.api.state import services

router = APIRouter(tags=["Analytics"])


@router.get(
    "/analytics/genres", summary="Глобальна статистика використання ігрових жанрів (REQ-F-011)"
)
def get_global_genre_analytics():
    """Return global project distribution across standardized genres (AC-F-011.5)."""
    all_subs = list(services.submission_service._submissions.values())
    stats = aggregate_genre_stats(all_subs)
    return [{"genre": s.genre, "count": s.count, "percentage": s.percentage} for s in stats]


@router.get(
    "/analytics/engines", summary="Глобальна статистика використання ігрових рушіїв (REQ-F-009)"
)
def get_global_engine_analytics():
    """Return global game engine distribution across all submissions (AC-F-009)."""
    all_subs = list(services.submission_service._submissions.values())
    stats = aggregate_engine_stats(all_subs)
    return [{"engine": s.engine, "count": s.count, "percentage": s.percentage} for s in stats]


@router.get(
    "/jams/{jam_id}/analytics/engines", summary="Статистика ігрових рушіїв конкретного джему"
)
def get_jam_engine_analytics(jam_id: str):
    """Return game engine distribution for a specific jam; raises 404 if jam not found."""
    jam = services.jam_service.get_jam(jam_id)
    if not jam:
        raise ProblemDetailsException(
            status=404, title="Not Found", detail=f"Джем '{jam_id}' не знайдено."
        )

    jam_subs = services.submission_service.list_submissions_by_jam(jam_id)
    stats = aggregate_engine_stats(jam_subs)
    return [{"engine": s.engine, "count": s.count, "percentage": s.percentage} for s in stats]
