import tempfile
import unittest
from pathlib import Path

from docx import Document

from parsers.common import make_doc_id
from parsers.docx_parser import parse_docx
from parsers.pdf_parser import parse_pdf


class TestParsers(unittest.TestCase):
    def test_make_doc_id_and_collision(self):
        used: set[str] = set()
        self.assertEqual(make_doc_id(Path("02_Лабораторные_работы/Лабораторная_1_Карта.docx"), used), "D02-1")
        self.assertEqual(make_doc_id(Path("01_Общие_материалы/04_Правила.docx"), used), "D01-04")
        self.assertEqual(make_doc_id(Path("03_Контексты/01_Пром/Учебные_документы/01_Инструкция.docx"), used), "D03-01-УЧ-01")
        self.assertEqual(make_doc_id(Path("05_Итог/02_Памятка.docx"), used), "D05-02")
        # Коллизия
        self.assertEqual(make_doc_id(Path("02_Лабораторные_работы/Лабораторная_1_Другая.docx"), used), "D02-1-b")
        self.assertEqual(make_doc_id(Path("02_Лабораторные_работы/Лабораторная_1_Третья.docx"), used), "D02-1-c")

    def test_parse_docx_structure_and_tables(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sample.docx"
            doc = Document()
            doc.add_heading("Тестовый документ", level=1)
            doc.add_heading("1. Назначение", level=2)
            doc.add_paragraph("• первый пункт")
            doc.add_paragraph("• второй пункт")

            tbl = doc.add_table(rows=2, cols=2)
            tbl.cell(0, 0).text = "Колонка А"
            tbl.cell(0, 1).text = "Колонка Б"
            merged = tbl.cell(1, 0).merge(tbl.cell(1, 1))
            merged.text = "Объединённая ячейка"

            box = doc.add_table(rows=1, cols=1)
            box.cell(0, 0).text = "Текст в рамке"

            doc.save(str(p))
            title, body = parse_docx(p)

        self.assertEqual(title, "Тестовый документ")
        self.assertIn("# Тестовый документ", body)
        self.assertIn("## 1. Назначение", body)
        self.assertIn("- первый пункт\n- второй пункт", body)
        self.assertIn("| Колонка А | Колонка Б |", body)
        self.assertIn("| --- | --- |", body)
        # Объединённая ячейка не должна дублироваться
        self.assertIn("| Объединённая ячейка |  |", body)
        # Вырожденная таблица 1x1 выводится обычным абзацем
        self.assertIn("Текст в рамке", body)
        self.assertNotIn("| Текст в рамке |", body)

    def test_parse_pdf_real_file(self):
        pdf_dir = Path(__file__).resolve().parent.parent / "course" / "02_Лабораторные_работы"
        pdfs = sorted(pdf_dir.glob("*.pdf"))
        self.assertTrue(pdfs, "Не найдены PDF в course/02_Лабораторные_работы")
        title, body = parse_pdf(pdfs[0])
        self.assertTrue(title.strip())
        self.assertGreater(len(body.strip()), 200)


if __name__ == "__main__":
    unittest.main()
