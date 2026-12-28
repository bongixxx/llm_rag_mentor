import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import rag


class TestRAGHelpers(unittest.TestCase):
    def test_chunk_document_numbered_with_dot_and_duplicates(self):
        md = (
            "---\n"
            "doc_id: D02-1\n"
            "title: Тест\n"
            "course: Курс\n"
            "---\n\n"
            "# Тест\n\n"
            "## 1. Назначение\n\n"
            "Первый текст раздела 1.\n\n"
            "## 1. Повтор\n\n"
            "Второй текст с тем же номером.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "doc.md"
            p.write_text(md, encoding="utf-8")
            chunks = rag.chunk_document(p)

        self.assertEqual(len(chunks), 2)
        self.assertEqual(chunks[0]["section"], "1")
        self.assertEqual(chunks[0]["section_title"], "Назначение")
        self.assertEqual(chunks[1]["section"], "1_2")
        self.assertNotEqual(chunks[0]["id"], chunks[1]["id"])

    def test_split_long_table_repeats_header(self):
        header = "| Параметр | Значение |\n| --- | --- |"
        rows = [f"| Пункт {i} | Описание довольно длинной строки номер {i} |" for i in range(15)]
        table = header + "\n" + "\n".join(rows)
        parts = rag.split_long(table, max_chars=300)
        self.assertGreater(len(parts), 1)
        for part in parts:
            self.assertTrue(part.startswith(header), f"Нет заголовка таблицы в части:\n{part}")

    def test_match_sources_precision_and_ambiguity(self):
        hits = [
            (0.8, {"doc_id": "D02-1", "doc_title": "Лаб 1", "section": "1.2", "section_title": "Цель"}),
            (0.7, {"doc_id": "D02-2", "doc_title": "Лаб 2", "section": "1", "section_title": "Введение"}),
            (0.6, {"doc_id": "D02-3", "doc_title": "Лаб 3", "section": "1", "section_title": "Введение"}),
        ]
        # D02-1 §1 не должно совпасть с D02-1 §1.2
        matched, invalid = rag.match_sources(["D02-1 §1"], hits)
        self.assertEqual(matched, [])
        self.assertEqual(invalid, ["D02-1 §1"])

        # Голое §1 при двух документах с разделом 1 должно быть отклонено
        matched, invalid = rag.match_sources(["§1"], hits)
        self.assertEqual(matched, [])
        self.assertEqual(invalid, ["§1"])

        # Точная ссылка и однозначный §1.2 принимаются
        matched, invalid = rag.match_sources(["D02-2 §1", "§1.2"], hits)
        self.assertEqual(invalid, [])
        self.assertEqual([rag.ref(c) for c in matched], ["D02-2 §1", "D02-1 §1.2"])

    def test_chunk_metadata_and_multiindex_isolation(self):
        md_a = (
            "---\n"
            "doc_id: A1\n"
            "title: Курс Альфа\n"
            "course: Альфа\n"
            "source: course/a.docx\n"
            "---\n\n"
            "# Курс Альфа\n\n"
            "## 1. Насос\n\n"
            "Давление установки альфа равно 0,25 МПа.\n"
        )
        md_b = (
            "---\n"
            "doc_id: B1\n"
            "title: Курс Бета\n"
            "course: Бета\n"
            "source: course/b.docx\n"
            "---\n\n"
            "# Курс Бета\n\n"
            "## 1. Регламент\n\n"
            "Срок ответа по обращению бета равен десяти дням.\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            pa = Path(tmp) / "a.md"
            pb = Path(tmp) / "b.md"
            pa.write_text(md_a, encoding="utf-8")
            pb.write_text(md_b, encoding="utf-8")
            ca = rag.chunk_document(pa, course_id="alpha")
            cb = rag.chunk_document(pb, course_id="beta")

        self.assertEqual(ca[0]["source"], "course/a.docx")
        self.assertEqual(ca[0]["course_id"], "alpha")
        self.assertEqual(cb[0]["course_id"], "beta")

        idx_a = rag.Index(ca, np.array([[1.0, 0.0]], dtype=np.float32), {"kb_hash": "ha"}, course_id="alpha")
        idx_b = rag.Index(cb, np.array([[0.0, 1.0]], dtype=np.float32), {"kb_hash": "hb"}, course_id="beta")
        mi = rag.MultiIndex({"alpha": idx_a, "beta": idx_b})

        self.assertEqual(mi.course_ids, ["alpha", "beta"])
        self.assertEqual(mi.meta["chunks"], 2)

        # BM25 без обращения к LM Studio
        hits_bm25 = mi.search_bm25("обращению", k=5)
        self.assertEqual(len(hits_bm25), 1)
        self.assertEqual(hits_bm25[0][1]["course_id"], "beta")

        # Изоляция по course_ids в hybrid search
        with mock.patch("rag.embed", return_value=np.array([[1.0, 0.0]], dtype=np.float32)):
            only_alpha = mi.search("давление", k=5, course_ids=["alpha"])
            only_beta = mi.search("давление", k=5, course_ids=["beta"])
        self.assertEqual([c["course_id"] for _, c in only_alpha], ["alpha"])
        self.assertEqual([c["course_id"] for _, c in only_beta], ["beta"])
        self.assertIsNotNone(mi.get_chunk(ca[0]["id"], course_id="alpha"))
        self.assertIsNone(mi.get_chunk(ca[0]["id"], course_id="beta"))


if __name__ == "__main__":
    unittest.main()
