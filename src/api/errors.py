"""
Централізована обробка винятків за стандартом RFC 7807 (Problem Details for HTTP APIs).
Формує структуровані JSON-відповіді з медіа-типом application/problem+json та логує інциденти.
"""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.api.middleware import log_system_event
from src.auth.rbac import AccessDeniedError
from src.teams.service import TeamValidationError


class ProblemDetailsException(Exception):
    """Domain/HTTP exception serialized as an RFC 7807 Problem Details JSON response."""

    def __init__(
        self,
        status: int,
        title: str,
        detail: str,
        type_uri: str | None = None,
        instance: str | None = None,
        invalid_params: list | None = None,
    ):
        self.status = status
        self.title = title
        self.detail = detail
        self.type_uri = (
            type_uri or f"https://gamejam-analyzer.local/errors/{title.lower().replace(' ', '-')}"
        )
        self.instance = instance
        self.invalid_params = invalid_params or []


def create_problem_response(
    status: int,
    title: str,
    detail: str,
    instance: str = "",
    type_uri: str | None = None,
    invalid_params: list | None = None,
) -> JSONResponse:
    """Build an RFC 7807 ``application/problem+json`` response and log the incident."""
    type_uri = (
        type_uri or f"https://gamejam-analyzer.local/errors/{title.lower().replace(' ', '-')}"
    )
    payload = {
        "type": type_uri,
        "title": title,
        "status": status,
        "detail": detail,
        "instance": instance,
    }
    if invalid_params:
        payload["invalid_params"] = invalid_params

    # Фіксація інциденту в системному журналі аудиту
    log_system_event(
        "API_PROBLEM_DETAILS_RETURNED",
        {
            "status": status,
            "title": title,
            "detail": detail,
            "instance": instance,
            "invalid_params_count": len(invalid_params) if invalid_params else 0,
        },
    )

    return JSONResponse(status_code=status, content=payload, media_type="application/problem+json")


async def problem_exception_handler(request: Request, exc: ProblemDetailsException):
    """Handle explicit ``ProblemDetailsException`` instances."""
    return create_problem_response(
        status=exc.status,
        title=exc.title,
        detail=exc.detail,
        instance=exc.instance or request.url.path,
        type_uri=exc.type_uri,
        invalid_params=exc.invalid_params,
    )


async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Translate FastAPI/Pydantic ``RequestValidationError`` into RFC 7807 HTTP 422."""
    invalid_params = []
    for err in exc.errors():
        field_name = ".".join(str(loc) for loc in err.get("loc", []) if loc != "body")
        invalid_params.append({"name": field_name, "reason": err.get("msg", "Помилка валідації")})

    return create_problem_response(
        status=422,
        title="Unprocessable Entity",
        detail="Передані дані не відповідають вимогам схеми запиту.",
        instance=request.url.path,
        invalid_params=invalid_params,
    )


async def domain_validation_handler(request: Request, exc: ValueError):
    """Translate domain validation errors into RFC 7807 HTTP 422."""
    return create_problem_response(
        status=422,
        title="Unprocessable Entity",
        detail=str(exc),
        instance=request.url.path,
        invalid_params=[{"name": "payload", "reason": str(exc)}],
    )


async def team_conflict_handler(request: Request, exc: TeamValidationError):
    """Translate team membership conflicts into RFC 7807 HTTP 409."""
    return create_problem_response(
        status=409, title="Conflict", detail=str(exc), instance=request.url.path
    )


async def access_denied_handler(request: Request, exc: AccessDeniedError):
    """Translate RBAC ``AccessDeniedError`` into RFC 7807 HTTP 403."""
    return create_problem_response(
        status=403, title="Forbidden", detail=str(exc), instance=request.url.path
    )
