"""
Health & Diagnostics Router (SYS-01).
"""

import time
from datetime import UTC, datetime

from fastapi import APIRouter

router = APIRouter(tags=["System"])
_START_TIME = time.time()


@router.get("/health", summary="Перевірка доступності сервера та UTC часу")
def get_health():
    """Return service health status, version, current UTC timestamp, and uptime."""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "timestamp": datetime.now(UTC).isoformat(),
        "uptime_seconds": round(time.time() - _START_TIME, 1),
    }
