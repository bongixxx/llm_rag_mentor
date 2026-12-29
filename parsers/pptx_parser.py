"""Парсер .pptx в Markdown с сохранением слайдов, таблиц, списков и заметок докладчика."""
from __future__ import annotations

import re
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE

from .common import bullet, fallback_title, md_table, normalize_text

NUMBERED_SLIDE_RE = re.compile(r"^\d+\.\s+")


def _iter_shapes(shapes, offset_top: int = 0, offset_left: int = 0):
    items = []
    for sh in shapes:
        top = offset_top + (sh.top or 0)
        left = offset_left + (sh.left or 0)
        if sh.shape_type == MSO_SHAPE_TYPE.GROUP:
            items.extend(_iter_shapes(sh.shapes, top, left))
        else:
            items.append((top, left, sh))
    items.sort(key=lambda x: (x[0], x[1]))
    return items


def _table_rows(table) -> list[list[str]]:
    rows: list[list[str]] = []
    for row in table.rows:
        cells: list[str] = []
        seen_tc = set()
        for cell in row.cells:
            tc = cell._tc
            if tc in seen_tc:
                continue
            seen_tc.add(tc)
            parts = [normalize_text(p.text) for p in cell.text_frame.paragraphs if normalize_text(p.text)]
            cells.append(" ".join(parts))
        rows.append(cells)
    return rows


def parse_pptx(path: Path) -> tuple[str, str]:
    """Возвращает (title, body_md) для файла .pptx."""
    prs = Presentation(str(path))
    slide_sections: list[str] = []
    doc_title: str | None = None

    for idx, slide in enumerate(prs.slides, start=1):
        ordered_shapes = _iter_shapes(slide.shapes)
        title_shape_id = None
        slide_title = ""
        try:
            t_shape = slide.shapes.title
            if t_shape is not None and t_shape.has_text_frame:
                txt = normalize_text(t_shape.text_frame.text)
                if txt:
                    slide_title = txt
                    title_shape_id = t_shape.shape_id
        except Exception:
            pass

        if not slide_title:
            for _, _, sh in ordered_shapes:
                if sh.has_text_frame and not sh.has_table:
                    paras = [normalize_text(p.text) for p in sh.text_frame.paragraphs if normalize_text(p.text)]
                    if not paras:
                        continue
                    if len(paras) == 1 and len(paras[0]) <= 100:
                        slide_title = paras[0]
                        title_shape_id = sh.shape_id
                    break

        if idx == 1 and slide_title and not NUMBERED_SLIDE_RE.match(slide_title) and len(slide.shapes) <= 3:
            doc_title = slide_title

        heading_text = slide_title or f"Слайд {idx}"
        if NUMBERED_SLIDE_RE.match(heading_text):
            heading = f"## {heading_text}"
        else:
            heading = f"## {idx}. {heading_text}"

        blocks: list[tuple[str, str]] = []
        for _, _, sh in ordered_shapes:
            if title_shape_id is not None and sh.shape_id == title_shape_id:
                continue
            if sh.has_table:
                rendered = md_table(_table_rows(sh.table))
                if rendered:
                    blocks.append(("other", rendered))
            elif sh.has_text_frame:
                for p in sh.text_frame.paragraphs:
                    txt = normalize_text(p.text)
                    if not txt:
                        continue
                    line = bullet(txt)
                    if line.startswith("- "):
                        blocks.append(("list", line))
                    elif (p.level or 0) > 0:
                        blocks.append(("list", "- " + txt))
                    else:
                        blocks.append(("other", txt))

        notes_text = ""
        if slide.has_notes_slide:
            nf = slide.notes_slide.notes_text_frame
            if nf is not None:
                notes_lines = [normalize_text(p.text) for p in nf.paragraphs if normalize_text(p.text)]
                notes_text = "\n\n".join(notes_lines)

        if not blocks and not notes_text and not slide_title:
            continue

        parts: list[str] = []
        for i, (kind, text) in enumerate(blocks):
            if i > 0:
                prev_kind = blocks[i - 1][0]
                parts.append("\n" if kind == "list" and prev_kind == "list" else "\n\n")
            parts.append(text)
        body_part = "".join(parts)
        section = heading
        if body_part:
            section += "\n\n" + body_part
        if notes_text:
            section += "\n\n### Заметки к слайду\n\n" + notes_text
        slide_sections.append(section)

    title = doc_title or fallback_title(path)
    body = f"# {title}" + ("\n\n" + "\n\n".join(slide_sections) if slide_sections else "")
    return title, body
