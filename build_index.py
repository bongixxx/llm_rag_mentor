"""Шаг 1: нарезать документы из kb/ и построить индекс.  python build_index.py"""
import sys

import rag

if __name__ == "__main__":
    try:
        meta = rag.build_index()
    except rag.RAGError as e:
        sys.exit(str(e))
    print(f"Готово: {meta['chunks']} фрагментов из {len(meta['files'])} файлов, эмбеддинги: {meta['embed_model']}")
