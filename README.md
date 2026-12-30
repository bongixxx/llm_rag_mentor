# ИИ-наставник по учебному курсу (локальный RAG)

Локальный диалоговый ассистент, который отвечает на вопросы студентов **строго по загруженным материалам курса**, цитирует разделы-источники и отказывается выдумывать ответ, если информации нет в документах. Работает полностью локально без обращения к внешним облачным LLM.

## Возможности

- **Полностью локальный стек:** LM Studio (OpenAI-совместимый API) + `qwen3.5-9b-instruct` + `text-embedding-bge-m3`.
- **Конвертация материалов курса (`convert_course.py`):** парсит `.docx` (`python-docx`), `.pdf` (`pymupdf4llm` с запасным вариантом через PyMuPDF), `.pptx` (`python-pptx`) и `.xlsx` (`openpyxl`) в структурированные `.md`-файлы с front matter. Автоматически исключает дубли (при наличии пары `.docx` + `.pdf` берётся `.docx`) и служебные файлы (`*Исходные_ответы_для_анализа*`, `*Вопросы_для_проверки*`).
- **Мультикурсовые индексы (`MultiIndex`):** каждый курс хранит свой индекс в `data/courses/<course_id>/index/` (с обратной совместимостью с корневым `index/`). Студент может выбирать курсы в новом чате, а поиск работает строго по выбранным курсам.
- **Гибридный и быстрый поиск:** смысловой поиск по эмбеддингам + BM25 (объединение через RRF) для RAG-ответов, а также быстрый BM25 без обращения к LM Studio и полнотекстовый FTS5-поиск по истории чатов.
- **Защита от галлюцинаций и prompt injection:** строгий JSON-вывод (`evidence` → `status` → `answer` → `sources`), фиксированный шаблон отказа из кода и программная проверка ссылок/цитат по контексту (привязка к `doc_id` и номеру раздела).
- **Локальная история диалогов (SQLite v2):** хранит сессии (с привязкой к `course_ids`), сообщения, источники, оценки ответов (`+1`/`-1`) с причиной отзыва (`feedback_reason`) для KPI, избранное (`bookmarks`) и FTS5-индекс для поиска по чатам.
- **Готовность к десктопному UI:** фасад `Mentor` и хранилище `ChatHistory` не вызывают `sys.exit` — библиотечный код выбрасывает `RAGError`.
- **Встроенный стенд оценки (`run_eval.py`):** автопрогон контрольных вопросов и провокаций с формированием отчётов (`report.md`, `results.csv`, `results.json`).

## Структура проекта

```text
.
├── config.py          # Настройки моделей, путей и порогов (поддержка env)
├── list_models.py     # Проверка ID моделей на сервере LM Studio
├── parsers/           # Парсеры .docx, .pdf, .pptx и .xlsx в Markdown для RAG
│   ├── __init__.py
│   ├── common.py
│   ├── docx_parser.py
│   ├── pdf_parser.py
│   ├── pptx_parser.py
│   └── xlsx_parser.py
├── convert_course.py  # Шаг 0: конвертация course/ → kb/*.md
├── textmatch.py       # Мягкое сравнение текстов и проверка цитат
├── prompts.py         # Системный промпт, JSON-схема ответа и шаблон отказа
├── hybrid.py          # BM25 и объединение результатов через RRF
├── rag.py             # Ядро: нарезка, индексация, MultiIndex, поиск, вызов LLM и валидация
├── history.py         # Локальное хранилище диалогов на SQLite v2 (FTS5, избранное, отзывы)
├── mentor.py          # Фасад для CLI и будущего десктопного UI
├── build_index.py     # Шаг 1: сборка индекса из kb/*.md в index/ (или по курсу)
├── ask.py             # Шаг 2: вопрос, интерактивный чат и поиск по чатам/материалам
├── run_eval.py        # Шаг 3: прогон тестовых вопросов и генерация отчётов
├── tests/             # Unit-тесты (unittest)
├── course/            # Исходные материалы курса (.docx, .pdf, .pptx, .xlsx)
├── kb/                # Подготовленная база знаний (.md с front matter)
├── data/              # Локальные данные пользователя (история SQLite, индексы курсов; в .gitignore)
├── archive/ML-01/     # Архив предыдущего тестового курса (kb + eval)
├── eval/              # Контрольные вопросы и провокации (JSON)
└── results/           # Отчёты прогонов
```

## Быстрый старт

### 1. Требования

- Python 3.10+
- [LM Studio](https://lmstudio.ai/) с загруженными моделями:
  - LLM: `qwen3.5-9b-instruct`
  - Эмбеддинги: `text-embedding-bge-m3`

### 2. Установка зависимостей

```bash
pip install -r requirements.txt
```

### 3. Конвертация материалов курса (`.docx` / `.pdf` / `.pptx` / `.xlsx` → `kb/*.md`)

```bash
python convert_course.py
```

По умолчанию при наличии пары `.docx` + `.pdf` с одинаковым именем в одной папке используется `.docx` (приоритет можно поменять флагом `--prefer pdf|docx|pptx|xlsx`). Проверить без записи — `--dry-run`.

### 4. Запуск локального сервера LM Studio

1. Откройте LM Studio → вкладка **Developer**.
2. Загрузите модели и нажмите **Start Server** (по умолчанию `http://localhost:1234/v1`).
3. Проверьте доступные ID моделей:

```bash
python list_models.py
```

### 5. Построение индекса

```bash
python build_index.py
# Либо для отдельного курса:
python build_index.py --kb data/courses/ai/kb --out data/courses/ai/index --course-id ai
```

### 6. Запуск ассистента

```bash
python ask.py "Сколько длится лабораторная работа 1?" --debug
python ask.py "Вопрос" --courses ai,math
python ask.py --search "отклонение"   # поиск по чатам (FTS5) и материалам (BM25) без LLM
python ask.py                  # новая сессия диалога (пустая строка — выход)
python ask.py --continue       # продолжить последнюю сессию
python ask.py --session ID     # продолжить указанную сессию
python ask.py --list           # список сохранённых сессий
python ask.py --show ID        # вывести сессию в Markdown
python ask.py "Вопрос" --no-save
```

## История диалогов (SQLite v2)

Хранится локально в `data/history.sqlite3` (режим `WAL`, `foreign_keys = ON`, `recursive_triggers = ON`):

- `sessions` — сессии диалогов с привязкой к выбранным курсам (`course_ids`);
- `messages` — сообщения, источники, метаданные, оценка (`feedback`: `1`/`-1`/`NULL`) и причина отзыва (`feedback_reason`);
- `bookmarks` — избранные ответы с пользовательской заметкой;
- `messages_fts` — полнотекстовый индекс SQLite FTS5 (`unicode61`) с триггерами автообновления.

При старте выполняется безопасная миграция схемы `v1 → v2` без потери данных. В RAG передаются только последние `HISTORY_TURNS` (по умолчанию `2`) **вопросов** пользователя для понимания follow-up вопросов — ответы ассистента в промпт не подмешиваются.

## Для будущего десктопного UI

Используйте фасад `mentor.Mentor` и хранилище `history.ChatHistory`:

```python
from mentor import Mentor
import rag

try:
    mentor = Mentor()
    sid = mentor.new_session(course_ids=["default"])
    out = mentor.ask("Сколько длится лабораторная работа 1?", session_id=sid)
    print(out["text"])            # текст для студента со ссылкой на источник
    mentor.set_feedback(out["message_id"], -1, reason="Нет ссылки на таблицу")
    mentor.add_bookmark(out["message_id"], note="Для подготовки к защите")
    found = mentor.search("лабораторная", scope="all", hybrid=False)
    stats = mentor.history.feedback_stats()  # статистика KPI и by_reason
except rag.RAGError as e:
    print("Ошибка:", e)
```

## Запуск тестов

```bash
python -m unittest discover -s tests -v
```

## Серверная часть (Docker + PostgreSQL)

Центральный сервер (`server/`) не требует видеокарты и LM Studio — он хранит аккаунты (`student` / `teacher`), курсы, оригиналы методичек, готовые `index_bundle.zip`, банк вопросов самопроверки и оценки ответов (KPI ≥ 80%). Генерация ответов выполняется локально на ПК студента.

### Запуск через Docker Compose

1. Скопируйте `.env.example` в `.env` и задайте свои пароли и `JWT_SECRET`.
2. Поднимите PostgreSQL и API-сервер:

```bash
docker compose up -d --build
```

3. Для доступа из любых сетей по HTTPS (без белого IP) задайте `CLOUDFLARE_TUNNEL_TOKEN` в `.env` и запустите с профилем `tunnel`:

```bash
docker compose --profile tunnel up -d
```

Проверка состояния: `GET http://localhost:8000/api/health`. Документация Swagger: `http://localhost:8000/docs`.

### Основные группы API

- `/api/auth` — регистрация студента (обязательные имя/фамилия и академическая группа формата `РИ-340912`, опционально по `INVITE_CODE`) и преподавателя (по `TEACHER_INVITE_CODE`; если не задан — отключена), вход (JWT), профиль, поиск пользователей (`?role=student&q=...&group=...`) и список групп (`teacher`).
- `/api/courses` — CRUD курсов, загрузка/скачивание методичек (`.docx`/`.pdf`/`.pptx`/`.xlsx`), `index-bundle` (`.zip`), флаг `index_stale` (помечается при изменении файлов после сборки индекса), `sync-manifest` и запись студентов на курс (`GET/POST /api/courses/{id}/members`, `DELETE .../members/{user_id}`, `POST /api/courses/{id}/groups`, `DELETE .../groups/{group}`). Студент видит только курсы, на которые записан лично или через свою академическую группу.
- `/api/courses/{id}/quiz/*`, `/api/quiz/*` — банк вопросов самопроверки, черновики и одобрение (`teacher`), проверка ответов и личные попытки студента.
- `/api/feedback` — отправка оценок (`1`/`-1` + причина), просмотр отзывов, KPI-статистика (`GET /api/feedback/stats`) и экспорт CSV (`GET /api/feedback/export.csv`).

## Десктопное приложение «Аргумент» (`pywebview` + React)

Оболочка `pywebview` использует системный WebView2 на Windows (без встроенного Chromium), общается с **локальной LM Studio** (`localhost:1234`), хранит историю чатов/избранное/FTS5-поиск локально в SQLite и подключается к центральному серверу (`server/`) для авторизации, скачивания/загрузки курсов, самопроверки и отправки оценок KPI.

### Сборка фронтенда и запуск

```bash
cd desktop/frontend
npm install
npm run build
cd ../..

python run_desktop.py           # окно десктопа (pywebview)
python run_desktop.py --browser # запасной режим: открыть в системном браузере
```

Основные экраны (по макету Figma `LLM-PP`):
- **Новый чат / диалог** с выбором курсов для RAG-поиска, ссылками-пилюлями, панелью действий (`👍`/`👎` + причина отзыва, копировать, избранное). Кнопки «Объясни проще» и «Приведи пример» убраны, чтобы не нарушать требование строгости по материалам.
- **Панель «Источник»** с подсветкой дословных цитат (`evidence`) и кнопкой открытия оригинального файла.
- **Поиск** (`Все` / `Мои чаты` / `Лекции`, быстрый BM25/FTS5 и опциональный смысловой поиск), **Избранное** и **Самопроверка** по банку вопросов из БД.
- **Кабинет преподавателя**: курсы и загрузка материалов (с предупреждением при устаревшем индексе), сборка/загрузка `index_bundle.zip`, вкладка «Студенты курса» (добавление лично по поиску/логинам или целой академической группой), автогенерация черновиков вопросов самопроверки через LM Studio, одобрение вопросов, просмотр отзывов KPI и экспорт CSV. У студентов отображается кнопка «Обновить» при выходе новой версии индекса курса.

### Сборка установщика для студентов (`ArgumentSetup.exe`)

Установщик собирается в один файл `installer/output/ArgumentSetup.exe` (PyInstaller `--onedir` + Inno Setup 6) — ставится **без прав администратора**, создаёт ярлыки в меню «Пуск» и на рабочем столе и хранит пользовательские данные в `%LOCALAPPDATA%\Argument`.

```powershell
# Базовая сборка:
.\installer\build_installer.ps1

# Со встроенным адресом вашего сервера (чтобы студентам не вводить его вручную):
.\installer\build_installer.ps1 -ServerUrl "https://ваш-адрес-сервера"
```

Для работы приложения на ПК студента нужны только установленный `ArgumentSetup.exe` (в Windows 10/11 WebView2 уже встроен) и локальная LM Studio с моделями `qwen3.5-9b-instruct` и `text-embedding-bge-m3`.

## Оценка качества и старый курс ML-01

Материалы предыдущего тестового курса перенесены в `archive/ML-01/`. Для его прогона:

```powershell
$env:KB_DIR="archive/ML-01/kb"; $env:INDEX_DIR="archive/ML-01/index"
python build_index.py
python run_eval.py --questions archive/ML-01/eval/ML-01_questions.json --set all
```

## Переменные окружения

| Переменная | По умолчанию | Описание |
|---|---|---|
| `COURSE_DIR` | `course/` | Папка с исходными `.docx`/`.pdf`/`.pptx`/`.xlsx` |
| `KB_DIR` | `kb/` | Папка с `.md`-файлами базы знаний |
| `INDEX_DIR` | `index/` | Папка с построенным индексом по умолчанию |
| `COURSES_DIR` | `data/courses/` | Папка мультикурсовых индексов (`<course_id>/{kb,index,files}`) |
| `HISTORY_DB` | `data/history.sqlite3` | Файл БД истории диалогов |
| `HISTORY_TURNS` | `2` | Число предыдущих вопросов для контекста (`0` — выкл) |
| `INGEST_EXCLUDE` | `*Исходные_ответы_для_анализа*;*Вопросы_для_проверки*` | Маски исключения при конвертации (`;` как разделитель) |
| `LMSTUDIO_URL` | `http://localhost:1234/v1` | Адрес сервера LM Studio |
| `LLM_MODEL` | `qwen3.5-9b-instruct` | ID языковой модели |
| `EMBED_MODEL` | `text-embedding-bge-m3` | ID модели эмбеддингов |
| `CHUNK_MAX_CHARS` | `1500` | Макс. длина фрагмента при нарезке |
| `TOP_K` | `5` | Число фрагментов в контексте |
| `MIN_SCORE` | `0.30` | Порог отсечения нерелевантных вопросов |
| `HYBRID` | `1` | `1` — гибридный поиск (Dense + BM25), `0` — только Dense |
