# Game Jam Analyzer — REST API Service

Інформаційна система для обліку, криптографічного аудиту доброчесності (SHA-256), контролю Soft Deadline, мультикритеріального суддівства, жанрової класифікації та аналітики ігрових джемів (Python 3.12+, FastAPI, OpenAPI 3.0.3, RFC 7807).

---

## Залежності та конфігурація

- **Python**: `>= 3.12` (перевірено на Python 3.13 / 3.14 через `uv`).
- **Залежності**: зафіксовані у [`requirements.txt`](./requirements.txt) (`fastapi`, `uvicorn`, `pydantic`, `httpx`, `pytest`, `pyyaml`, `openapi-spec-validator`) та [`pyproject.toml`](./pyproject.toml).
- **Конфігурація доступу (RBAC)**: роль користувача передається через HTTP-заголовок `X-User-Role` (`Guest`, `Participant`, `Judge`, `Organizer`). За замовчуванням використовується `Guest`.
- **Журнал виконання**: усі HTTP-запити, бізнес-події та помилки RFC 7807 записуються у форматі JSONL до `logs/system_execution.log`.

---

## Запуск локально без Docker (`uv` / Python)

### 1. Запуск сервера
```bash
uv run --with-requirements requirements.txt uvicorn src.api.app:app --host 127.0.0.1 --port 8000
```
Після запуску доступні:
- **Swagger UI (Інтерактивна документація)**: `http://127.0.0.1:8000/docs`
- **ReDoc**: `http://127.0.0.1:8000/redoc`
- **Health Check**: `http://127.0.0.1:8000/health`

### 2. Запуск тестів
```bash
uv run --with-requirements requirements.txt pytest -v
```
*Запускає повний комплекс із 41 тесту (BDD, Unit, Integration, Addendum 02).*

### 3. Перевірка стилю коду (Coding Convention: PEP 8 / Ruff)
```bash
uv run --with ruff ruff check src tests
uv run --with ruff ruff format --check src tests
```

### 4. Валідація OpenAPI 3.0.3 та генерація довідника коду
```bash
uv run --with openapi-spec-validator openapi-spec-validator docs/openapi.yaml
uv run --with-requirements requirements.txt --with pdoc pdoc src -o docs/api_reference --docformat google
```

---

## Швидкий запуск через Docker

### 1. Запуск веб-сервера
```bash
docker compose up -d
```

### 2. Запуск тестів у контейнері
```bash
docker compose run --rm test
```

### 3. Зупинка сервера
```bash
docker compose down
```

---

## Документація проєкту

- [Посібник користувача (End-User Guide)](./docs/user-guide.md)
- [Технічний опис архітектури](./docs/architecture.md)
- [Конвенція оформлення коду та теги документування](./docs/coding-convention-and-tags.md)
- [OpenAPI 3.0.3 контракт](./docs/openapi.yaml)
- [Автогенерований довідник коду (`pdoc`)](./docs/api_reference/index.html)
- [Специфікація вимог (SRS v1.0)](./spec/srs.md) та [Адендум №2 (Жанри)](./spec/addendum-02-genres.md)
- [Матриця простежуваності (RTM)](./spec/traceability-matrix.md)
