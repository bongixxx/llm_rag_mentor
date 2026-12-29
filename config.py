"""Настройки проекта. Любую можно переопределить переменной окружения."""
import os
import sys
from pathlib import Path

IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", ROOT))

COURSE_DIR = Path(os.getenv("COURSE_DIR", ROOT / "course"))  # исходные .docx / .pdf курса
KB_DIR = Path(os.getenv("KB_DIR", ROOT / "kb"))              # сюда кладём .md-документы базы знаний
INDEX_DIR = Path(os.getenv("INDEX_DIR", ROOT / "index"))     # сюда пишется индекс (создаётся build_index.py)
RESULTS_DIR = ROOT / "results"                               # отчёты прогона

_default_data_dir = (
    (Path(os.getenv("LOCALAPPDATA") or Path.home()) / "Argument")
    if IS_FROZEN
    else (ROOT / "data")
)
DATA_DIR = Path(os.getenv("MENTOR_DATA_DIR", _default_data_dir))  # локальные данные пользователя
COURSES_DIR = Path(os.getenv("COURSES_DIR", DATA_DIR / "courses"))  # мультикурсовое хранилище <course_id>/{kb,index,files}
HISTORY_DB = Path(os.getenv("HISTORY_DB", DATA_DIR / "history.sqlite3"))

LMSTUDIO_URL = os.getenv("LMSTUDIO_URL", "http://localhost:1234/v1")   # локальный сервер LM Studio
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3.5-9b-instruct")   # ТОЧНЫЙ id из `python list_models.py`
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-bge-m3")   # ТОЧНЫЙ id из `python list_models.py`

CHUNK_MAX_CHARS = int(os.getenv("CHUNK_MAX_CHARS", "1500"))  # длинные разделы режем на части
TOP_K = int(os.getenv("TOP_K", "5"))                         # сколько фрагментов отдаём модели
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.30"))            # порог релевантности (калибруется по отчёту!)
COURSE_NAME = os.getenv("COURSE_NAME", "")                   # если пусто — берётся из front matter документа
HYBRID = os.getenv("HYBRID", "1") == "1"
HISTORY_TURNS = int(os.getenv("HISTORY_TURNS", "2"))         # сколько предыдущих вопросов учитывать (0 — выкл)
INGEST_EXCLUDE = [p for p in os.getenv(
    "INGEST_EXCLUDE",
    "*Исходные_ответы_для_анализа*;*Вопросы_для_проверки*",
).split(";") if p]
