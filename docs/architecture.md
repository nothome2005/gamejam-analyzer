# Технічний опис архітектури системи Game Jam Analyzer

- **Версія документа**: 1.0 (Фінальна, синхронізована з кодом `src/` та `docs/openapi.yaml`)
- **Архітектурний стиль**: Модульний моноліт із чітким поділом шарів (Layered Modular Architecture) та RESTful API (FastAPI + OpenAPI 3.0.3).

---

## 1. Шарова структура та модулі (`src/`)

1. **Шар представлення (Presentation / API Layer — `src/api/`)**:
   - `src/api/app.py`: ініціалізація FastAPI, підключення CORS, `StructuredLoggingMiddleware` та глобальних обробників помилок RFC 7807.
   - `src/api/routers/`: маршрутизатори REST API (`health.py`, `jams.py`, `teams.py`, `submissions.py`, `evaluations.py`, `leaderboard.py`, `analytics.py`, `catalog.py`).
   - `src/api/serializers.py`: перетворення доменних об'єктів у JSON-контракти OpenAPI 3.0.3 (`JamResponse`, `TeamResponse`, `SubmissionResponse`, `EvaluationResponse`, `CatalogProjectItem`).
   - `src/api/errors.py`: централізована модель помилок **RFC 7807 Problem Details** (`application/problem+json`) для статусів 400, 403, 404, 409, 422.
   - `src/api/middleware.py`: наскрізне JSONL-логування HTTP-запитів та інжекція заголовків `X-Request-ID`, `X-Response-Time-Ms`.
   - `src/api/state.py`: DI-контейнер `ServiceContainer`, що забезпечує ізоляцію стану сервісів.

2. **Доменний та сервісний шар (Domain & Application Layer)**:
   - `src/jams/`: моделі (`Jam`, `JamCreate`, `JamStatus`) та сервіс `JamService` з валідацією хронології дедлайнів (`REQ-F-001`).
   - `src/teams/`: моделі (`Participant`, `Team`) та сервіс `TeamService` з контролем унікальності членства в межах джему (`REQ-F-002`).
   - `src/submissions/`: моделі (`Submission`, `SubmissionCreate`, `SubmissionStatus`), валідатори (`validate_sha256_hash`, `validate_git_url`, `validate_genres`), політика м'якого дедлайну (`DeadlineService`) та `SubmissionService` (`REQ-F-003`..`005`, `REQ-F-011`).
   - `src/evaluations/`: моделі (`Evaluation`, `EvaluationCreate`) та `EvaluationService` із валідацією 5-бальної шкали та запобіганням конфлікту інтересів судді (`REQ-F-007`).
   - `src/distribution/`: валідація зовнішніх посилань дистрибуції та ліміту білда $\le 500$ МБ (`REQ-F-004`).
   - `src/analytics/`: детермінований розрахунок лідерборду `calculate_leaderboard` (`REQ-F-008`), агрегація статистики рушіїв `aggregate_engine_stats` (`REQ-F-009`) та жанрів `aggregate_genre_stats` (`REQ-F-011`).
   - `src/catalog/`: сервіс публічного каталогу `CatalogService` із пагінацією та фільтрацією за `engine` і `genre` (`REQ-F-010`, `REQ-F-011`).

3. **Шар безпеки, аудиту та інтеграції (Cross-Cutting & Infrastructure Layer)**:
   - `src/auth/rbac.py`: рольова модель `Role` (`Guest`, `Participant`, `Judge`, `Organizer`) та ізоляція етапу `Under Review` (`REQ-F-006`, `REQ-NF-002`).
   - `src/audit/logger.py`: незмінний журнал аудиту змін сутностей `AuditLogger` (`REQ-NF-003`).
   - `src/adapters/git_adapter.py`: абстрактний інтерфейс `GitProviderAdapter` та реалізації для GitHub/GitLab (`REQ-NF-006`).
   - `src/client/draft_storage.py`: клієнтський адаптер автозбереження чернеток форм (`REQ-NF-004`).

---

## 2. Потік обробки запиту

```text
HTTP Request
   │
   ▼
StructuredLoggingMiddleware (assigns X-Request-ID, starts timer)
   │
   ▼
FastAPI Router (Pydantic DTO validation -> 422 RFC 7807 on failure)
   │
   ▼
RBAC / Domain Service (JamService, SubmissionService, DeadlineService, EvaluationService)
   │
   ├──► Domain Exception (AccessDeniedError / ValidationError / TeamValidationError)
   │         └─► RFC 7807 Handler -> application/problem+json + JSONL Audit Log
   │
   └──► Domain Result -> Serializer (src/api/serializers.py) -> HTTP 200/201 JSON
```

---

## 3. Автоматично згенерований довідник коду

Повний HTML-довідник модулів, класів, методів та їхніх сигнатур згенеровано з docstring-коментарів за допомогою `pdoc` і збережено у каталозі [`docs/api_reference/`](./api_reference/index.html).
Контрактний довідник REST API описано у [`docs/openapi.yaml`](./openapi.yaml) та доступно інтерактивно за маршрутами `/docs` (Swagger UI) і `/redoc` (ReDoc).
