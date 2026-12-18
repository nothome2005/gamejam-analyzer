# Інструкція з підключення локальних LLM (Ollama, LM Studio, llama.cpp, Basalt)

**Game Jam Analyzer Studio** автоматично працює з будь-якими локальними серверами, сумісними з OpenAI `/v1/chat/completions`, а також має вбудований парсер без ключа (`Heuristic`) і підтримку Google Gemini.

## Рекомендовані моделі для точного парсингу джемів (JSON)

| ОЗП / VRAM | Модель | Чому добре підходить |
|---|---|---|
| 6–8 ГБ | `qwen2.5:7b-instruct` (Q4_K_M) | Відмінний JSON-формат, українська та англійська |
| 8–10 ГБ | `qwen3:8b` / `gemma-3-12b-it` (Q4) | Краще розуміє дати, правила та списки проєктів |
| 12–16 ГБ | `qwen2.5:14b-instruct` / `mistral-small` | Максимальна точність при скануванні великих сторінок |

> **Порада**: встановіть `temperature = 0.0 – 0.1` та контекст не менше **8192 токенів** (`-c 8192`).
> Парсер автоматично прибирає `<think>...</think>`-блоки (DeepSeek-R1, Qwen3, Basalt), markdown-обгортки та зайві коми, знижує `response_format` (`json_schema` → `json_object` → plain) і робить автоматичний повтор для виправлення JSON.

---

## 1. Ollama (найпростіший старт)

```powershell
# Встановлення моделі (один раз)
ollama pull qwen2.5:7b-instruct

# Запуск сервера (автоматично слухає 11434)
ollama serve
```
У вікні **Settings → AI / LLM Scanner Provider**:
1. Натисніть пресет **Ollama (Local)** (`http://127.0.0.1:11434/v1`).
2. Натисніть **Test & Load Models** — модель підтягнеться автоматично.
3. Натисніть **Save Settings**.

---

## 2. LM Studio

1. Відкрийте **LM Studio** → вкладка **Developer / Local Server**.
2. Завантажте instruct-модель (наприклад, `Qwen2.5-7B-Instruct` або `Qwen3-8B`).
3. Увімкніть **CORS** і запустіть сервер на порту **`1234`**.
4. У **Settings** натисніть **LM Studio** (`http://127.0.0.1:1234/v1`) → **Test & Load Models** → **Save Settings**.

---

## 3. llama.cpp (`llama-server`)

> Використовуйте порт **`8081`** (щоб не конфліктував із портом `8080` самого Studio).

```powershell
llama-server.exe -m models\Qwen2.5-7B-Instruct-Q4_K_M.gguf --host 127.0.0.1 --port 8081 -c 8192 -ngl 99
```
У **Settings** натисніть **llama.cpp (llama-server)** (`http://127.0.0.1:8081/v1`) → **Test & Load Models** → **Save Settings**.

---

## 4. Basalt / vLLM / KoboldCpp / Jan / LocalAI

Будь-який локальний рушій з OpenAI-сумісним API `/v1/chat/completions` підключається через пресет **Basalt (OpenAI-compat)** (типово `http://127.0.0.1:8000/v1`) або **Custom OpenAI-Compatible**.

- Якщо **Basalt** працює на іншому порту — змініть `Base URL` (додавати `/v1` не обов'язково, застосунок сам нормалізує шлях) і натисніть **Test & Load Models**.
- Якщо сервер вимагає локальний ключ — введіть його у полі **API Key** (він живе лише в пам'яті поточної сесії та не зберігається у Git або на диск).

---

## Як отримати максимальну якість парсингу

1. Залишайте увімкненим **`Deep scan /rules & /entries`** — застосунок безпечно підтягне до 2 підсторінок того самого джему (правила, призи, подані ігри) і передасть їх моделі разом із головною сторінкою.
2. У вкладці **Submit Game** можна вставити посилання на сторінку конкретної гри (`itch.io` або `GitHub`) і натиснути **`✦ Auto-Fill`** — локальна LLM сама заповнить назву, рушій, жанри (1–3 з 10 нормативних), Git URL, Build URL та орієнтовний розмір.
3. Якщо сайт блокує автоматичне завантаження сторінки (403/Cloudflare), перейдіть на вкладку **Paste HTML / Text** у **AI Scanner**, вставте скопійований текст сторінки — локальна LLM однаково розбере його в чистий JSON для імпорту.
4. Переконайтеся, що перед кліком **Import Jam to API** ви переглянули попередження (`warnings`) та дати UTC (`start_time < submission_deadline < review_deadline`).
