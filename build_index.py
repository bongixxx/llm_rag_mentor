"""Шаг 1: нарезать документы из kb/ и построить индекс.  python build_index.py"""
import rag

if __name__ == "__main__":
    meta = rag.build_index()
    print(f"Готово: {meta['chunks']} фрагментов из {meta['files']}, эмбеддинги: {meta['embed_model']}")
