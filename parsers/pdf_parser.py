"""Парсер .pdf в Markdown (pymupdf4llm с запасным вариантом через PyMuPDF)."""
from __future__ import annotations

import re
from pathlib import Path

from .common import bullet, fallback_title, normalize_text

HEADER_LINE_RE = re.compile(r"^(#{1,6})\s+(.*)$")
SEP_LINE_RE = re.compile(r"^-{3,}\s*$")
PAGE_NUM_RE = re.compile(r"^\s*\d+\s*$")
HYPHEN_JOIN_RE = re.compile(r"([A-Za-zА-Яа-яЁё])-\n([a-zа-яё])")


def _clean_heading(text: str) -> str:
    text = text.replace("**", "").replace("__", "")
    # Одиночные _ для курсива убираем, сохраняя возможные подчёркивания внутри слов
    text = re.sub(r"(?<!\w)_+|_+(?!\w)", "", text)
    return normalize_text(text)


def _postprocess(md: str) -> str:
    lines = md.replace("\r\n", "\n").split("\n")
    cleaned: list[str] = []
    levels: list[int] = []

    for raw in lines:
        if SEP_LINE_RE.match(raw) or PAGE_NUM_RE.match(raw):
            continue
        m = HEADER_LINE_RE.match(raw.strip())
        if m:
            lvl = len(m.group(1))
            levels.append(lvl)
            cleaned.append(f"{'#' * lvl} {_clean_heading(m.group(2))}")
            continue
        stripped = raw.strip()
        if not stripped:
            cleaned.append("")
            continue
        if stripped.startswith("|"):
            cleaned.append(raw.rstrip())
        else:
            cleaned.append(bullet(normalize_text(stripped)))

    if levels:
        shift = min(levels) - 1
        if shift > 0:
            shifted: list[str] = []
            for line in cleaned:
                m = HEADER_LINE_RE.match(line)
                if m:
                    lvl = max(1, len(m.group(1)) - shift)
                    shifted.append(f"{'#' * lvl} {m.group(2)}")
                else:
                    shifted.append(line)
            cleaned = shifted

    text = "\n".join(cleaned)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _fallback_fitz(path: Path) -> str:
    import fitz

    parts: list[str] = []
    with fitz.open(str(path)) as doc:
        for page in doc:
            raw = page.get_text("text").replace("\r\n", "\n")
            raw = HYPHEN_JOIN_RE.sub(r"\1\2", raw)
            paras = []
            for chunk in re.split(r"\n\s*\n", raw):
                lines = [bullet(normalize_text(ln)) for ln in chunk.splitlines()
                         if ln.strip() and not PAGE_NUM_RE.match(ln)]
                if lines:
                    if all(ln.startswith("- ") for ln in lines):
                        paras.append("\n".join(lines))
                    else:
                        paras.append(" ".join(lines))
            if paras:
                parts.append("\n\n".join(paras))
    return "\n\n".join(parts)


def parse_pdf(path: Path) -> tuple[str, str]:
    """Возвращает (title, body_md) для файла .pdf."""
    try:
        import pymupdf4llm

        md = pymupdf4llm.to_markdown(str(path), write_images=False)
        body = _postprocess(md)
    except Exception:
        body = _fallback_fitz(path)

    title: str | None = None
    for line in body.splitlines():
        m = HEADER_LINE_RE.match(line)
        if m:
            title = m.group(2).strip()
            break
    return title or fallback_title(path), body
