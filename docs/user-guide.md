# Посібник користувача (End-User Guide): Game Jam Analyzer

Цей документ описує основні користувацькі сценарії роботи з REST API інформаційної системи **Game Jam Analyzer** відповідно до реалізованих ендпоінтів, рольової моделі та термінології специфікації (`spec/srs.md`, `spec/addendum-02-genres.md`).

---

## 1. Ролі користувачів

Роль передається в HTTP-заголовку `X-User-Role`:
- **`Guest`** (за замовчуванням) — перегляд відкритих джемів, публічного каталогу проєктів, лідерборду та аналітики рушіїв/жанрів.
- **`Participant`** — створення команди, приєднання до команди за інвайт-кодом, подання та оновлення сабмішну.
- **`Judge`** — доступ до сабмішнів та оцінок на етапі закритого суддівства (`Under Review`), виставлення оцінок.
- **`Organizer`** — створення джемів, керування життєвим циклом статусів джему, повний доступ на етапі `Under Review`.

---

## 2. Основні користувацькі сценарії

### Сценарій 1. Створення ігрового джему (Organizer)
**Ендпоінт**: `POST /jams`  
**Умова**: `start_time < submission_deadline < review_deadline` (формат UTC ISO 8601).

```json
{
  "title": "Winter Game Jam 2026",
  "theme": "Frozen Time",
  "start_time": "2026-12-01T10:00:00Z",
  "submission_deadline": "2026-12-03T18:00:00Z",
  "review_deadline": "2026-12-06T18:00:00Z",
  "penalty_per_hour_percent": 5.0
}
```
**Очікуваний результат**: HTTP `201 Created`, об'єкт джему зі згенерованим `id` та статусом `Active`.

---

### Сценарій 2. Реєстрація команди та приєднання учасника (Participant)
1. **Створення команди**: `POST /jams/{jam_id}/teams`  
   Передається назва команди (`name`) та дані капітана (`captain`: `user_id`, `name`, `specialization`).  
   **Результат**: HTTP `201 Created` з унікальним `invite_code` (наприклад, `INV-A1B2C3`).
2. **Приєднання учасника**: `POST /teams/{team_id}/members`  
   Передається `invite_code` та об'єкт `member`.  
   **Обмеження**: один користувач може належати лише до однієї команди в межах одного джему; при порушенні повертається HTTP `409 Conflict` (`application/problem+json`).

---

### Сценарій 3. Подання проєкту (Submission) з аудитом та жанрами
**Ендпоінт**: `POST /jams/{jam_id}/submissions`

Обов'язкові та опціональні поля:
- `team_id`, `title` (або `project_name`), `engine` (наприклад, `"Godot 4.3"`), `git_url`, `commit_hash`.
- `sha256_checksum`: рівно 64 шістнадцяткові символи (`^[a-fA-F0-9]{64}$`).
- `build_size_mb`: розмір дистрибутиву в МБ (ліміт: $\le 500.0$ МБ).
- `genres` *(опціонально, Addendum 02)*: масив від 1 до 3 жанрів зі стандартизованої таксономії:
  `Action`, `Adventure`, `Puzzle`, `RPG`, `Strategy`, `Platformer`, `Roguelike`, `Visual Novel`, `Horror`, `Simulation`.

**Політика Soft Deadline**:
- Якщо робота подана після `submission_deadline`, але до `review_deadline`, вона приймається зі статусом `201 Created`, `is_late: true`, обчислюються `late_minutes` та штраф `penalty_points`.
- При невалідному SHA-256, перевищенні 500 МБ або невідомому жанрі повертається HTTP `422 Unprocessable Entity` у форматі RFC 7807.

---

### Сценарій 4. Верифікація контрольної суми SHA-256
**Ендпоінт**: `POST /submissions/{submission_id}/verify-hash`  
Тіло запиту: `{"provided_sha256": "<64 hex chars>"}`.  
**Результат**: HTTP `200 OK` із полями `is_valid` (`true`/`false`), `git_commit_verified`, `expected_sha256` та `provided_sha256`.

---

### Сценарій 5. Закрите суддівство та оцінювання (Judge)
1. **Переведення джему у фазу суддівства**: `PATCH /jams/{jam_id}/status` з `{"status": "Under Review"}`.
2. **Ізоляція доступу (RBAC)**:
   - Запит `GET /submissions/{submission_id}` або `GET /submissions/{submission_id}/evaluations` із заголовком `X-User-Role: Guest` повертає **HTTP `403 Forbidden`** (`application/problem+json`).
   - Із заголовком `X-User-Role: Judge` або `Organizer` доступ дозволено (`200 OK`).
3. **Виставлення оцінки**: `POST /submissions/{submission_id}/evaluations`  
   Критерії (цілі числа від `1` до `5`): `gameplay_score`, `theme_score`, `originality_score`, `visual_score`, `audio_score` (та опціонально `code_quality`, `feedback_comment`).

---

### Сценарій 6. Лідерборд, публічний каталог та аналітика (Guest)
- **Лідерборд джему**: `GET /jams/{jam_id}/leaderboard` — повертає ранжований список із `rank`, `raw_score`, `penalty_points` та `final_score`.
- **Публічний каталог проєктів**: `GET /catalog/projects?engine=Godot&genre=Platformer&page=1&page_size=10` — фільтрація за рушієм і жанром з пагінацією.
- **Аналітика рушіїв**: `GET /analytics/engines` та `GET /jams/{jam_id}/analytics/engines`.
- **Аналітика жанрів (Addendum 02)**: `GET /analytics/genres` — повертає кількість і частку (%) проєктів за кожним жанром.
