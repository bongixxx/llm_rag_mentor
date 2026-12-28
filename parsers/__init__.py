"""Пакет парсеров учебных документов (.docx, .pdf) в Markdown для RAG."""
from __future__ import annotations

from pathlib import Path

from .docx_parser import parse_docx
from .pdf_parser import parse_pdf

SUPPORTED = {".docx", ".pdf"}


def parse_file(path: Path) -> tuple[str, str]:
    """Диспетчер парсинга по расширению файла. Возвращает (title, body_md)."""
    ext = path.suffix.lower()
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".pdf":
        return parse_pdf(path)
    raise ValueError(f"Неподдерживаемый формат файла: {path.name}")
