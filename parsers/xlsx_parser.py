"""Парсер .xlsx в Markdown с обработкой объединённых заголовков и пустых шаблонных строк."""
from __future__ import annotations

import re
from pathlib import Path

from openpyxl import load_workbook

from .common import bullet, fallback_title, md_table, normalize_text

TEMPLATE_NUM_RE = re.compile(r"^\d+$")


def _cell_str(val) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return normalize_text(str(val))


def _is_template_row(row: list[str]) -> bool:
    """Отсеивает пустые шаблонные строки вида ['2', '', '', ...]."""
    non_empty = [i for i, c in enumerate(row) if c]
    if len(non_empty) == 1 and non_empty[0] == 0 and TEMPLATE_NUM_RE.match(row[0]):
        return True
    return False


def _flush_table(buf: list[list[str]], blocks: list[tuple[str, str]]) -> None:
    if not buf:
        return
    # Оставляем только столбцы, в которых есть хотя бы одно непустое значение
    ncols = max(len(r) for r in buf)
    keep_cols = [c for c in range(ncols) if any(c < len(r) and r[c] for r in buf)]
    if not keep_cols:
        buf.clear()
        return
    compact: list[list[str]] = []
    for r in buf:
        row = [r[c] if c < len(r) else "" for c in keep_cols]
        if not any(row) or _is_template_row(row):
            continue
        compact.append(row)
    buf.clear()
    if not compact:
        return
    rendered = md_table(compact)
    if rendered:
        blocks.append(("other", rendered))


def parse_xlsx(path: Path) -> tuple[str, str]:
    """Возвращает (title, body_md) для файла .xlsx."""
    wb = load_workbook(str(path), data_only=True)
    try:
        visible = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
        sheets = visible or list(wb.worksheets)

        doc_title: str | None = None
        sections: list[str] = []

        for s_idx, ws in enumerate(sheets):
            # Карта горизонтального span для верхней левой ячейки объединённого диапазона
            merged_span: dict[tuple[int, int], int] = {}
            merged_skip: set[tuple[int, int]] = set()
            for mr in ws.merged_cells.ranges:
                span = mr.max_col - mr.min_col + 1
                if span > 1:
                    merged_span[(mr.min_row, mr.min_col)] = span
                    for r in range(mr.min_row, mr.max_row + 1):
                        for c in range(mr.min_col, mr.max_col + 1):
                            if (r, c) != (mr.min_row, mr.min_col):
                                merged_skip.add((r, c))

            blocks: list[tuple[str, str]] = []
            tbl_buf: list[list[str]] = []

            for r_idx, row in enumerate(ws.iter_rows(values_only=False), start=1):
                values: list[str] = []
                non_empty_cols: list[tuple[int, str, int]] = []  # (col_idx, text, h_span)
                for c_idx, cell in enumerate(row, start=1):
                    if (r_idx, c_idx) in merged_skip:
                        values.append("")
                        continue
                    txt = _cell_str(cell.value)
                    values.append(txt)
                    if txt:
                        non_empty_cols.append((c_idx, txt, merged_span.get((r_idx, c_idx), 1)))

                if not non_empty_cols:
                    _flush_table(tbl_buf, blocks)
                    continue

                if len(non_empty_cols) == 1:
                    _, txt, h_span = non_empty_cols[0]
                    if h_span > 1 or len(txt) > 80 or not tbl_buf:
                        _flush_table(tbl_buf, blocks)
                        if s_idx == 0 and doc_title is None and len(txt) <= 120:
                            doc_title = txt
                        line = bullet(txt)
                        kind = "list" if line.startswith("- ") else "other"
                        blocks.append((kind, line))
                        continue

                tbl_buf.append(values)

            _flush_table(tbl_buf, blocks)

            if blocks:
                sheet_parts: list[str] = []
                for i, (kind, text) in enumerate(blocks):
                    if i > 0:
                        prev_kind = blocks[i - 1][0]
                        sheet_parts.append("\n" if kind == "list" and prev_kind == "list" else "\n\n")
                    sheet_parts.append(text)
                sections.append(f"## {normalize_text(ws.title)}\n\n" + "".join(sheet_parts))

        title = doc_title or fallback_title(path)
        body = f"# {title}" + ("\n\n" + "\n\n".join(sections) if sections else "")
        return title, body
    finally:
        wb.close()
