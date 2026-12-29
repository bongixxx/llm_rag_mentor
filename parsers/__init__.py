"""Пакет парсеров учебных документов (.docx, .pdf, .pptx, .xlsx) в Markdown для RAG."""
from __future__ import annotations

from pathlib import Path

from .docx_parser import parse_docx
from .pdf_parser import parse_pdf
from .pptx_parser import parse_pptx
from .xlsx_parser import parse_xlsx

SUPPORTED = {".docx", ".pdf", ".pptx", ".xlsx"}


def parse_file(path: Path) -> tuple[str, str]:
    """Диспетчер парсинга по расширению файла. Возвращает (title, body_md)."""
    ext = path.suffix.lower()
    if ext == ".docx":
        return parse_docx(path)
    if ext == ".pdf":
        return parse_pdf(path)
    if ext == ".pptx":
        return parse_pptx(path)
    if ext == ".xlsx":
        return parse_xlsx(path)
    raise ValueError(f"Неподдерживаемый формат файла: {path.name}")
