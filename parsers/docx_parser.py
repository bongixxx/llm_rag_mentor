"""Парсер .docx в Markdown с сохранением заголовков, списков и таблиц."""
from __future__ import annotations

import re
from pathlib import Path

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from .common import bullet, fallback_title, md_table, normalize_text

HEADING_RE = re.compile(r"^(?:heading|заголовок)\s*(\d)", re.I)


def _heading_level(p: Paragraph) -> int | None:
    style_name = (p.style.name or "").strip() if p.style is not None else ""
    if style_name.lower() in ("title", "название"):
        return 1
    m = HEADING_RE.match(style_name)
    if m:
        return max(1, min(6, int(m.group(1))))
    ppr = p._p.pPr
    if ppr is not None:
        ol = ppr.find(qn("w:outlineLvl"))
        if ol is not None and ol.get(qn("w:val")) is not None:
            try:
                lvl = int(ol.get(qn("w:val")))
                if 0 <= lvl <= 5:
                    return lvl + 1
            except ValueError:
                pass
    return None


def _is_list_item(p: Paragraph) -> bool:
    style_name = (p.style.name or "").lower() if p.style is not None else ""
    if "list" in style_name or "список" in style_name:
        return True
    ppr = p._p.pPr
    if ppr is not None and ppr.find(qn("w:numPr")) is not None:
        return True
    return False


def _table_rows(tbl: Table) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in tbl.rows:
        cells: list[str] = []
        seen_tc = set()
        for cell in row.cells:
            tc = cell._tc
            if tc in seen_tc:
                continue
            seen_tc.add(tc)
            txt = " ".join(normalize_text(p.text) for p in cell.paragraphs if normalize_text(p.text))
            cells.append(txt)
        rows.append(cells)
    return rows


def parse_docx(path: Path) -> tuple[str, str]:
    """Возвращает (title, body_md) для файла .docx."""
    doc = Document(str(path))
    blocks: list[tuple[str, str]] = []  # ("list"|"other", text)
    h1_title: str | None = None
    first_heading: str | None = None

    for el in doc.element.body.iterchildren():
        tag = el.tag
        if tag == qn("w:p"):
            p = Paragraph(el, doc)
            text = normalize_text(p.text)
            if not text:
                continue
            lvl = _heading_level(p)
            if lvl is not None:
                if first_heading is None:
                    first_heading = text
                if lvl == 1 and h1_title is None:
                    h1_title = text
                blocks.append(("other", "#" * lvl + " " + text))
                continue
            line = bullet(text)
            if line.startswith("- "):
                blocks.append(("list", line))
            elif _is_list_item(p):
                blocks.append(("list", "- " + text))
            else:
                blocks.append(("other", text))
        elif tag == qn("w:tbl"):
            tbl = Table(el, doc)
            rendered = md_table(_table_rows(tbl))
            if rendered:
                blocks.append(("other", rendered))
        # w:sdt (оглавления) и прочие элементы пропускаем

    out: list[str] = []
    for i, (kind, text) in enumerate(blocks):
        if i > 0:
            prev_kind = blocks[i - 1][0]
            sep = "\n" if kind == "list" and prev_kind == "list" else "\n\n"
            out.append(sep)
        out.append(text)

    title = h1_title or first_heading or fallback_title(path)
    return title, "".join(out)
