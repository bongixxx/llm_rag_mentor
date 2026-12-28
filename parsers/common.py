"""Общие вспомогательные функции для парсеров DOCX/PDF."""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

BULLET_RE = re.compile(r"^[•▪●–—∙·◦]\s+")
LEADING_NUM_RE = re.compile(r"^(\d+)")
ANY_NUM_RE = re.compile(r"(\d+)")
LETTER_RE = re.compile(r"[A-Za-zА-Яа-яЁё]+")


def normalize_text(s: str) -> str:
    """Нормализация пробелов и служебных символов."""
    s = unicodedata.normalize("NFC", s)
    s = s.replace("\xa0", " ").replace("\xad", "")
    s = re.sub(r"[ \t]+", " ", s)
    return s.strip()


def bullet(s: str) -> str:
    """Заменяет распространённые маркеры списков в начале строки на '- '."""
    return BULLET_RE.sub("- ", s)


def md_table(rows: list[list[str]]) -> str:
    """Преобразует таблицу в Markdown; вырожденные 1xN/Nx1 возвращает абзацами."""
    cleaned: list[list[str]] = []
    for row in rows:
        cells = [normalize_text(c.replace("\n", " ")) for c in row]
        if any(cells):
            cleaned.append(cells)
    if not cleaned:
        return ""
    ncols = max(len(r) for r in cleaned)
    if len(cleaned) == 1 or ncols == 1:
        parts = [c for r in cleaned for c in r if c]
        return "\n\n".join(parts)

    def fmt(r: list[str]) -> str:
        padded = r + [""] * (ncols - len(r))
        return "| " + " | ".join(c.replace("|", r"\|") for c in padded) + " |"

    sep = "| " + " | ".join("---" for _ in range(ncols)) + " |"
    return "\n".join([fmt(cleaned[0]), sep, *(fmt(r) for r in cleaned[1:])])


def _part_token(part: str) -> str:
    m = LEADING_NUM_RE.match(part)
    if m:
        return m.group(1)
    m = ANY_NUM_RE.search(part)
    if m:
        return m.group(1)
    letters = "".join(LETTER_RE.findall(part))
    return (letters[:2] or "XX").upper()


def make_doc_id(rel_path: Path, used: set[str]) -> str:
    """Строит короткий уникальный doc_id без точек из относительного пути."""
    parts = [*rel_path.parent.parts, rel_path.stem]
    tokens = [_part_token(p) for p in parts if p and p != "."]
    base = "D" + "-".join(tokens)
    if base not in used:
        used.add(base)
        return base
    for code in range(ord("b"), ord("z") + 1):
        cand = f"{base}-{chr(code)}"
        if cand not in used:
            used.add(cand)
            return cand
    i = 2
    while f"{base}-{i}" in used:
        i += 1
    cand = f"{base}-{i}"
    used.add(cand)
    return cand


def fallback_title(path: Path) -> str:
    """Заголовок по умолчанию из имени файла (без ведущих цифр)."""
    stem = re.sub(r"^\d+[_\s-]+", "", path.stem)
    return normalize_text(stem.replace("_", " ")) or path.stem


def render_document(meta: dict, body_md: str) -> str:
    """Собирает итоговый Markdown с YAML front matter и переводами строк '\\n'."""
    order = ["doc_id", "title", "course", "source", "source_format", "generated_by"]
    lines = ["---"]
    for k in order:
        if k in meta and meta[k] is not None:
            v = str(meta[k]).replace("\n", " ").strip()
            lines.append(f"{k}: {v}")
    for k, v in meta.items():
        if k not in order and v is not None:
            lines.append(f"{k}: {str(v).replace(chr(10), ' ').strip()}")
    lines.append("---")
    text = "\n".join(lines) + "\n\n" + body_md.replace("\r\n", "\n").strip() + "\n"
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text
