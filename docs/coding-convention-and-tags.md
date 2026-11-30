# Конвенція оформлення коду (Coding Convention) та теги документування

- **Проєкт**: Game Jam Analyzer (`gamejam-analyzer`)
- **Мова та стек**: Python 3.12+ / FastAPI / Pydantic v2 / pytest
- **Базова конвенція**: [PEP 8 – Style Guide for Python Code](https://peps.python.org/pep-0008/)
- **Конвенція docstring**: [PEP 257](https://peps.python.org/pep-0257/) + **Google Python Style Guide (Docstrings)**
- **Автоматизований інструмент контролю**: `Ruff` (конфігурація у [`pyproject.toml`](../pyproject.toml))
- **Генератор автодокументації**: `pdoc` (`--docformat google`)

---

## 1. Правила оформлення коду (PEP 8 + Ruff)

У файлі `pyproject.toml` закріплено такі правила:
- **Довжина рядка**: `line-length = 100` символів.
- **Відступи**: 4 пробіли (`indent-style = "space"`), закінчення рядків `LF`.
- **Лапки**: подвійні лапки (`quote-style = "double"`).
- **Сортування імпортів (`I001`)**: стандартна бібліотека $\rightarrow$ сторонні пакети $\rightarrow$ локальні модулі (`src.*`).
- **Сучасна типізація Python 3.12+ (`UP006`, `UP045`, `RUF013`)**: вбудовані дженерики (`list[T]`, `dict[K, V]`), об'єднання типів (`T | None`), явне успадкування `StrEnum` (`UP042`).
- **Заборона невикористаних імпортів і змінних (`F401`, `RUF059`)** та чисте сортування `__all__` (`RUF022`).

---

## 2. Теги документування програмного коду (Google Docstring Format)

Для автоматичної генерації технічної документації (`pdoc`) та підтримки машиночитаності коду в усіх публічних модулях, класах і функціях `src/` застосовуються стандартизовані секційні теги:

| Тег / Секція | Призначення | Приклад використання |
|---|---|---|
| **Module docstring** | Опис призначення модуля та трасування до вимог SRS | `"""Soft Deadline evaluation ... (REQ-F-005)."""` |
| `Args:` | Перелік вхідних параметрів функції/методу, їхня роль і обмеження | `submitted_at: UTC timestamp when the submission was sent.` |
| `Returns:` | Опис типу, структури та інваріантів поверненого результату | `DeadlineResult with is_late, late_minutes, penalty_points.` |
| `Raises:` | Перелік винятків, які може згенерувати метод, та умови їх виникнення | `AccessDeniedError: If submission_status == "Under Review"...` |
| `Attributes:` | Опис полів датакласів, моделей та DTO | `final_score: Non-negative final score.` |
| **FastAPI / OpenAPI tags** | Декоратори маршрутів (`tags=["Jams"]`, `summary=...`) для Swagger/ReDoc | `@router.post("/jams", summary="Створення джему")` |

---

## 3. Верифікація відповідності глосарію предметної області

Усі ключові програмні сутності відповідають нормативному глосарію `spec/srs.md` (Ubiquitous Language):
- `Jam`, `JamStatus`, `JamService` $\leftrightarrow$ *Джем (Game Jam)*
- `Participant`, `Team`, `TeamService` $\leftrightarrow$ *Учасник / Команда*
- `Submission`, `SubmissionStatus`, `SubmissionService` $\leftrightarrow$ *Сабмішн (Проєкт)*
- `DeadlineService`, `DeadlineResult`, `is_late`, `penalty_points` $\leftrightarrow$ *М'який дедлайн (Soft Deadline)*
- `Evaluation`, `EvaluationService` $\leftrightarrow$ *Оцінювання журі (Judge Evaluation)*
- `LeaderboardEntry`, `calculate_leaderboard` $\leftrightarrow$ *Лідерборд (Leaderboard)*
- `EngineStat`, `GenreStat`, `VALID_GENRES` $\leftrightarrow$ *Ігровий рушій / Жанрова таксономія*
