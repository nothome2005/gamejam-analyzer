# Game Jam Analyzer Studio (GUI + AI/LLM Scanner)

Окремий веб-застосунок у гілці `feat/gui-llm-scanner`, який **не змінює** базовий REST API (`v1.0.0-final`, `src/api/app.py`), але підключається до нього (як зовнішнього сервера або у вбудованому режимі `--embedded`) і додає повноцінний GUI та AI/LLM-сканер ігрових джемів за посиланнями.

## Можливості

- **AI/LLM-сканер URL, пакетний сканер та парсер сирого HTML/тексту**:
  - Витягує назву, тему, опис, правила, призи, хронологію UTC (`start < submission < review`), штраф Soft Deadline, ігрові рушії, до 3 нормативних жанрів (`Addendum 02`) і знайдені проєкти (Itch.io / GameJolt / GitHub).
  - Підтримує **3 провайдери**:
    1. **Google Gemini** (`google-genai` Interactions API, модель `gemini-4-hydrogen`, строга JSON-схема Pydantic) — активується ключем `GEMINI_API_KEY` або через вікно **Налаштування**.
    2. **OpenAI-compatible / Ollama** (наприклад, `http://127.0.0.1:11434/v1`) — працює з локальними LLM або зовнішніми API.
    3. **Вбудований евристичний парсер** (працює без ключів та без інтернет-доступу до LLM: JSON-LD `Event`, OpenGraph, дати, ключові слова, жанри, посилання).
  - Захист від SSRF (блокує локальні/приватні IP-адреси при скануванні зовнішніх URL).
- **1-клік імпорт** розпізнаного джему (та знайдених проєктів) прямо у ваш REST API (`POST /jams`, `PATCH /status`, `POST /teams`, `POST /submissions`).
- **Повний GUI за вайрфреймами РГР** (8 розділів, темна й світла теми, адаптивна верстка):
  1. AI-сканер URL / пакетний режим / сирий HTML
  2. Публічний каталог (фільтр за 10 жанрами, рушієм, пошук)
  3. Ігрові джеми (створення через `<dialog>`, перемикання статусів)
  4. Команди (інвайт-коди, додавання/виключення, індикація `409 Conflict`)
  5. Сабмішн і **Web Crypto SHA-256 генератор** (локально в браузері + `Verify Hash` + автозбереження чернетки в `localStorage`)
  6. Кабінет журі (5 критеріїв 1–5 + демонстрація **RBAC `403 Forbidden`** на етапі `Under Review`)
  7. Лідерборд і SVG-графіки аналітики рушіїв/жанрів + експорт CSV
  8. Локальна історія сканувань (SQLite) + живий журнал запитів до REST API із латентністю

## Запуск

### Варіант 0 — Готовий standalone `.exe` для Windows (без установки Python!)
Запустіть `dist\GameJamAnalyzerStudio.exe` або розпакуйте `dist\GameJamAnalyzerStudio-win64-portable.zip` на будь-який ПК з Windows 10/11. Застосунок сам піднімає вбудований REST API (`src.api.app`), зберігає історію сканів у `%APPDATA%\GameJamAnalyzer\scanner_history.db` і відкривається в окремому вікні (`--app` режим Edge/Chrome або системний браузер).

Перезбірка standalone `.exe` та `.zip`:
```powershell
uv run --with-requirements requirements.txt --with pyinstaller python gui_app/build_windows.py
```

### Варіант 1 — Одним запуском (вбудований REST API)
```powershell
uv run --with-requirements requirements.txt python -m gui_app --embedded --port 8080
```
Або запустіть `gui_app\start_gui.bat`.

### Варіант 2 — Підключення до окремо запущеного REST API (`:8000`)
```powershell
# Термінал 1: базовий API
uv run --with-requirements requirements.txt uvicorn src.api.app:app --port 8000

# Термінал 2: Studio GUI
uv run --with-requirements requirements.txt python -m gui_app --api-url http://127.0.0.1:8000 --port 8080
```

Відкрийте `http://127.0.0.1:8080`. Для живого Gemini AI встановіть `GEMINI_API_KEY` (або введіть ключ у вікні **Налаштування** лише на поточну сесію браузера).
