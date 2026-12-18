"""Настройки проекта. Любую можно переопределить переменной окружения."""
import os
from pathlib import Path

ROOT = Path(__file__).parent
KB_DIR = ROOT / "kb"            # сюда кладём .md-документы базы знаний
INDEX_DIR = ROOT / "index"      # сюда пишется индекс (создаётся build_index.py)
RESULTS_DIR = ROOT / "results"  # отчёты прогона

LMSTUDIO_URL = os.getenv("LMSTUDIO_URL", "http://localhost:1234/v1")   # локальный сервер LM Studio
LLM_MODEL = os.getenv("LLM_MODEL", "qwen3.5-9b-instruct")   # ТОЧНЫЙ id из `python list_models.py`
EMBED_MODEL = os.getenv("EMBED_MODEL", "text-embedding-bge-m3")   # ТОЧНЫЙ id из `python list_models.py`

CHUNK_MAX_CHARS = int(os.getenv("CHUNK_MAX_CHARS", "1500"))  # длинные разделы режем на части
TOP_K = int(os.getenv("TOP_K", "5"))                         # сколько фрагментов отдаём модели
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.30"))            # порог релевантности (калибруется по отчёту!)
COURSE_NAME = os.getenv("COURSE_NAME", "")                   # если пусто — берётся из front matter документа
HYBRID = os.getenv("HYBRID","1") == "1"