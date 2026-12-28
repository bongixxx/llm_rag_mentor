"""Шаг 1: нарезать документы из kb/ и построить индекс.

Примеры:
  python build_index.py
  python build_index.py --kb data/courses/ai/kb --out data/courses/ai/index --course-id ai
"""
import argparse
import sys
from pathlib import Path

import config as C
import rag


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--kb", type=Path, default=C.KB_DIR, help="папка с .md-документами")
    ap.add_argument("--out", type=Path, default=C.INDEX_DIR, help="папка для сохранения индекса")
    ap.add_argument("--course-id", default="default", help="идентификатор курса")
    a = ap.parse_args()
    try:
        meta = rag.build_index(kb_dir=a.kb, index_dir=a.out, course_id=a.course_id)
    except rag.RAGError as e:
        sys.exit(str(e))
    print(f"Готово: {meta['chunks']} фрагментов из {len(meta['files'])} файлов, "
          f"курс: {meta['course_id']}, эмбеддинги: {meta['embed_model']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
