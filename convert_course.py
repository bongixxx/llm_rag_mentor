"""Конвертация материалов курса (.docx / .pdf / .pptx / .xlsx) из course/ в Markdown-файлы для kb/.

Примеры:
  python convert_course.py
  python convert_course.py --prefer pdf --dry-run
  python convert_course.py --src course --out kb --course "Мой курс"
"""
from __future__ import annotations

import argparse
import collections
import fnmatch
import re
import sys
from pathlib import Path

import config as C
from parsers import SUPPORTED, parse_file
from parsers.common import make_doc_id, render_document

COURSE_RE = re.compile(r"Курс:\s*«([^»]+)»")
SUBHEADING_RE = re.compile(r"^#{2,6}\s+", re.M)
HEADER_RE = re.compile(r"^#{1,6}\s+", re.M)


def _is_excluded(rel_posix: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel_posix, pat) for pat in patterns)


def _is_generated(md_path: Path) -> bool:
    try:
        raw = md_path.read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n")
    except OSError:
        return False
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    if not m:
        return False
    return bool(re.search(r"^generated_by:\s*convert_course\s*$", m.group(1), re.M))


def _format_priority(prefer: str) -> list[str]:
    base = [f".{prefer}", ".docx", ".pdf", ".pptx", ".xlsx"]
    seen: list[str] = []
    for ext in base:
        if ext not in seen:
            seen.append(ext)
    return seen


def _collect(src: Path, prefer: str, excludes: list[str]):
    all_files = sorted(
        (p for p in src.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(src).as_posix(),
    )
    excluded: list[Path] = []
    unsupported: list[Path] = []
    by_key: dict[tuple[Path, str], dict[str, Path]] = {}

    for p in all_files:
        rel = p.relative_to(src)
        rel_posix = rel.as_posix()
        ext = p.suffix.lower()
        if ext not in SUPPORTED:
            unsupported.append(rel)
            continue
        if _is_excluded(rel_posix, excludes):
            excluded.append(rel)
            continue
        key = (rel.parent, rel.stem)
        by_key.setdefault(key, {})[ext] = p

    priority = _format_priority(prefer)
    chosen: list[Path] = []
    duplicates: list[Path] = []
    for key in sorted(by_key, key=lambda k: (k[0].as_posix(), k[1])):
        variants = by_key[key]
        pick = next((variants[e] for e in priority if e in variants), variants[sorted(variants)[0]])
        chosen.append(pick)
        for p in variants.values():
            if p != pick:
                duplicates.append(p.relative_to(src))

    return chosen, excluded, duplicates, unsupported


def convert_single_file(path: Path, out_dir: Path, doc_id: str,
                        course: str = "", source: str | None = None) -> dict:
    """Конвертирует один файл в {out_dir}/{doc_id}__{stem}.md и возвращает метаданные."""
    title, body = parse_file(path)
    ext = path.suffix.lower().lstrip(".")
    meta = {
        "doc_id": doc_id,
        "title": title,
        "course": course,
        "source": source if source is not None else path.name,
        "source_format": ext,
        "generated_by": "convert_course",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    out_name = f"{doc_id}__{path.stem}.md"
    out_path = out_dir / out_name
    out_path.write_text(render_document(meta, body), encoding="utf-8", newline="\n")
    return {
        **meta,
        "out_path": out_path,
        "out_name": out_name,
        "chars": len(body),
        "n_heads": len(HEADER_RE.findall(body)),
        "n_subheads": len(SUBHEADING_RE.findall(body)),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Конвертация .docx/.pdf/.pptx/.xlsx курса в kb/*.md")
    ap.add_argument("--src", type=Path, default=C.COURSE_DIR)
    ap.add_argument("--out", type=Path, default=C.KB_DIR)
    ap.add_argument("--prefer", choices=("docx", "pdf", "pptx", "xlsx"), default="docx")
    ap.add_argument("--course", default=C.COURSE_NAME)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-clean", action="store_true")
    a = ap.parse_args(argv)

    src = a.src.resolve()
    out = a.out.resolve()
    if not src.exists():
        print(f"Папка с материалами не найдена: {src}", file=sys.stderr)
        return 1

    chosen, excluded, duplicates, unsupported = _collect(src, a.prefer, C.INGEST_EXCLUDE)
    for rel in unsupported:
        print(f"  [пропущен: формат не поддерживается] {rel.as_posix()}")

    used_ids: set[str] = set()
    parsed: list[dict] = []
    errors = 0
    course_votes: collections.Counter[str] = collections.Counter()

    for path in chosen:
        rel = path.relative_to(src)
        doc_id = make_doc_id(rel, used_ids)
        try:
            title, body = parse_file(path)
        except Exception as e:
            errors += 1
            print(f"  [ОШИБКА] {doc_id} {rel.as_posix()}: {e}", file=sys.stderr)
            continue

        for m in COURSE_RE.finditer(body):
            course_votes[m.group(1).strip()] += 1

        parsed.append({
            "doc_id": doc_id,
            "rel": rel,
            "stem": path.stem,
            "ext": path.suffix.lower().lstrip("."),
            "title": title,
            "body": body,
            "n_heads": len(HEADER_RE.findall(body)),
            "n_subheads": len(SUBHEADING_RE.findall(body)),
        })

    course_name = a.course.strip() or (course_votes.most_common(1)[0][0] if course_votes else "")

    if not a.dry_run:
        out.mkdir(parents=True, exist_ok=True)
        if not a.no_clean:
            for existing in out.glob("*.md"):
                if _is_generated(existing):
                    existing.unlink()

    for item in parsed:
        meta = {
            "doc_id": item["doc_id"],
            "title": item["title"],
            "course": course_name,
            "source": f"course/{item['rel'].as_posix()}",
            "source_format": item["ext"],
            "generated_by": "convert_course",
        }
        md_text = render_document(meta, item["body"])
        out_name = f"{item['doc_id']}__{item['stem']}.md"
        if not a.dry_run:
            (out / out_name).write_text(md_text, encoding="utf-8", newline="\n")
        warn = "  ⚠ нет заголовков ##/###" if item["n_subheads"] == 0 else ""
        print(f"  {item['doc_id']:14} [{item['ext']}] заголовков={item['n_heads']:2} "
              f"симв={len(item['body']):6}  {item['rel'].as_posix()}{warn}")

    print(
        f"\nСводка: конвертировано={len(parsed)}, исключено={len(excluded)}, "
        f"дублей пропущено={len(duplicates)}, неподдерживаемых={len(unsupported)}, "
        f"ошибок={errors}"
        + (f", курс=«{course_name}»" if course_name else "")
        + (" [dry-run]" if a.dry_run else "")
    )
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
