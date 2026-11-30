# Звіт із перевірки документації проти коду та інтерфейсу

- **Проєкт**: Game Jam Analyzer (`gamejam-analyzer`)
- **Дата перевірки**: 2026-11-30
- **Обсяг перевірки**: `README.md`, `docs/openapi.yaml`, `docs/api_reference/`, `docs/architecture.md`, `docs/user-guide.md` проти фактичної реалізації в `src/` та `tests/`.

---

## 1. Перевірка інструкцій README у контрольованому середовищі

| Перевірена інструкція / команда | Результат виконання | Статус |
|---|---|:---:|
| `uv run --with-requirements requirements.txt pytest -v` | 41/41 тестів пройдено (100% PASS) | ✅ PASS |
| `uv run --with ruff ruff check src tests` | `All checks passed!` (0 помилок) | ✅ PASS |
| `uv run --with ruff ruff format --check src tests` | `63 files already formatted` | ✅ PASS |
| `uv run --with-requirements requirements.txt openapi-spec-validator docs/openapi.yaml` | `docs/openapi.yaml: OK` | ✅ PASS |
| `uv run --with-requirements requirements.txt --with pdoc pdoc src -o docs/api_reference --docformat google` | Згенеровано HTML-довідник для всіх модулів `src/` | ✅ PASS |

---

## 2. Перевірка API-документації (`docs/openapi.yaml` та `pdoc`) проти фактичного коду (`src/`)

1. **Звірка маршрутів (Routes Parity)**:
   - Кількість шляхів у FastAPI (`app.openapi()['paths']`): **18**.
   - Кількість шляхів у `docs/openapi.yaml`: **18**.
   - Розбіжності (відсутні або зайві маршрути): **0** (`set()`).
2. **Звірка docstring-покриття (`pdoc` / AST-аудит)**:
   - Перевірено всі публічні модулі, класи та функції у `src/` (крім допоміжного `mock_server.py` з ЛР4).
   - Покриття docstring-ами: **150 з 150 об'єктів (100%, 0 пропусків)**.
   - Усі публічні методи містять опис призначення, параметрів (`Args:`), результату (`Returns:`) та умов винятків (`Raises:`).

---

## 3. Перевірка користувацької документації (`docs/user-guide.md`) проти фактичного API/UX

Усі 6 сценаріїв з `docs/user-guide.md` виконано програмно через `TestClient(app)`:
1. **Сценарій 1 (Створення джему)**: `POST /jams` $\rightarrow$ `201 Created`, статус `Active`. (Під час першого прогону виявлено, що приклади дат `2026-11-*` стали минулими відносно поточної дати `2026-11-30` і спричиняли `DeadlineExceededError`; дати в прикладі актуалізовано на `2026-12-01`..`2026-12-06`).
2. **Сценарій 2 (Команди та інвайт-код)**: `POST /jams/{jam_id}/teams` (`201`) $\rightarrow$ `POST /teams/{team_id}/members` (`200`).
3. **Сценарій 3 (Подання сабмішну з жанрами)**: `POST /jams/{jam_id}/submissions` (`201`), перевірено жанри `["Platformer", "Puzzle"]` та SHA-256.
4. **Сценарій 4 (Верифікація SHA-256)**: `POST /submissions/{sub_id}/verify-hash` (`200`, `is_valid: true`).
5. **Сценарій 5 (Закрите суддівство та оцінювання)**: `PATCH /jams/{jam_id}/status` (`Under Review`) $\rightarrow$ `GET` із `X-User-Role: Guest` повернув `403 Forbidden` (`application/problem+json`); `POST /evaluations` (`201`).
6. **Сценарій 6 (Лідерборд, каталог, аналітика)**: усі 4 GET-ендпоінти повернули `200 OK`.

**Висновок**: Документація на 100% відповідає фактичній реалізації системи.
