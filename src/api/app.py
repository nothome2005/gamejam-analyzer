"""
Головний серверний додаток REST API інформаційної системи «Game Jam Analyzer».
Реалізовано на FastAPI за стандартами OpenAPI 3.0.3 та RFC 7807 (Problem Details).
"""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from src.api.errors import (
    ProblemDetailsException,
    access_denied_handler,
    domain_validation_handler,
    problem_exception_handler,
    team_conflict_handler,
    validation_exception_handler,
)
from src.api.middleware import StructuredLoggingMiddleware
from src.api.routers import (
    analytics,
    catalog,
    evaluations,
    health,
    jams,
    leaderboard,
    submissions,
    teams,
)
from src.auth.rbac import AccessDeniedError
from src.evaluations.service import EvaluationError
from src.jams.service import JamValidationError
from src.submissions.validators import SubmissionValidationError
from src.teams.service import TeamValidationError

app = FastAPI(
    title="Game Jam Analyzer REST API",
    description="Офіційне серверне REST API інформаційної системи обліку та аналізу ігрових джемів.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# 1. Підключення CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 2. Наскрізне структуроване логування (LOGS)
app.add_middleware(StructuredLoggingMiddleware)

# 3. Реєстрація обробників помилок (RFC 7807 Problem Details)
app.add_exception_handler(ProblemDetailsException, problem_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(TeamValidationError, team_conflict_handler)
app.add_exception_handler(SubmissionValidationError, domain_validation_handler)
app.add_exception_handler(JamValidationError, domain_validation_handler)
app.add_exception_handler(EvaluationError, domain_validation_handler)
app.add_exception_handler(AccessDeniedError, access_denied_handler)

# 4. Підключення роутерів
app.include_router(health.router)
app.include_router(jams.router)
app.include_router(teams.router)
app.include_router(submissions.router)
app.include_router(evaluations.router)
app.include_router(leaderboard.router)
app.include_router(analytics.router)
app.include_router(catalog.router)
