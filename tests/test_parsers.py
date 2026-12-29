import tempfile
import unittest
from pathlib import Path

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from parsers.common import make_doc_id
from parsers.docx_parser import parse_docx
from parsers.pdf_parser import parse_pdf
from parsers.pptx_parser import parse_pptx
from parsers.xlsx_parser import parse_xlsx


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

    def test_parse_pptx_synthetic_and_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "deck.pptx"
            prs = Presentation()
            s1 = prs.slides.add_slide(prs.slide_layouts[1])
            s1.shapes.title.text = "1. Введение в тему"
            tf = s1.placeholders[1].text_frame
            tf.text = "• Первый тезис"
            p2 = tf.add_paragraph()
            p2.text = "Второй тезис"
            p2.level = 1

            tbl_shape = s1.shapes.add_table(2, 2, Inches(1), Inches(4), Inches(6), Inches(1.5))
            tbl = tbl_shape.table
            tbl.cell(0, 0).text = "Параметр"
            tbl.cell(0, 1).text = "Значение"
            tbl.cell(1, 0).text = "Скорость"
            tbl.cell(1, 1).text = "10"

            s1.notes_slide.notes_text_frame.text = "Пояснение для докладчика."
            prs.save(str(p))

            title, body = parse_pptx(p)

        self.assertTrue(title.strip())
        self.assertIn("## 1. Введение в тему", body)
        self.assertIn("- Первый тезис\n- Второй тезис", body)
        self.assertIn("| Параметр | Значение |", body)
        self.assertIn("| Скорость | 10 |", body)
        self.assertIn("### Заметки к слайду", body)
        self.assertIn("Пояснение для докладчика.", body)

        real = (Path(__file__).resolve().parent.parent
                / "course" / "05_Итоговая_работа" / "Шаблон_итоговой_презентации.pptx")
        self.assertTrue(real.exists())
        r_title, r_body = parse_pptx(real)
        self.assertTrue(r_title.strip())
        self.assertIn("## 1. Профессиональная задача", r_body)
        self.assertIn("## 7.", r_body)

    def test_parse_xlsx_synthetic_and_real(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "sheet.xlsx"
            wb = Workbook()
            ws1 = wb.active
            ws1.title = "Инструкция"
            ws1.merge_cells("A1:C1")
            ws1["A1"] = "Журнал наблюдений"
            ws1.append([])
            ws1.append(["№", "Показатель", "Комментарий"])
            ws1.append([1, "Расход", "Норма"])
            ws1.append([2, "", ""])  # пустая шаблонная строка — должна отброситься
            ws1.append([3, None, ""])

            ws2 = wb.create_sheet("Дополнительно")
            ws2.append(["Примечание", "Проверено"])
            ws2.append(["Итог", 5.0])
            wb.save(str(p))

            title, body = parse_xlsx(p)

        self.assertEqual(title, "Журнал наблюдений")
        self.assertIn("## Инструкция", body)
        self.assertIn("| № | Показатель | Комментарий |", body)
        self.assertIn("| 1 | Расход | Норма |", body)
        self.assertNotIn("| 2 |", body)
        self.assertNotIn("| 3 |", body)
        self.assertIn("## Дополнительно", body)
        self.assertIn("| Итог | 5 |", body)

        tmpl_dir = Path(__file__).resolve().parent.parent / "course" / "04_Шаблоны_для_студентов"
        for name in ("Журнал_замечаний.xlsx", "Таблица_проверки_ответов.xlsx"):
            fp = tmpl_dir / name
            self.assertTrue(fp.exists(), f"Не найден {fp}")
            rt, rb = parse_xlsx(fp)
            self.assertTrue(rt.strip())
            self.assertGreater(len(rb), 300)


if __name__ == "__main__":
    unittest.main()
