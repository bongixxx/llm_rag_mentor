import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
