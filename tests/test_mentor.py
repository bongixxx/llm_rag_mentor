import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import rag
from history import ChatHistory
from mentor import Mentor


class TestMentorFacade(unittest.TestCase):
    def _make_index(self) -> rag.MultiIndex:
        ca = [{
            "id": "A1:1:0", "doc_id": "A1", "doc_title": "Курс Альфа",
            "course": "Альфа", "course_id": "alpha", "source": "a.docx",
            "file": "a.md", "section": "1", "section_title": "Установка",
            "parent": "", "part": 0, "text": "Установка УН-2 является учебным макетом насоса.",
        }]
        cb = [{
            "id": "B1:1:0", "doc_id": "B1", "doc_title": "Курс Бета",
            "course": "Бета", "course_id": "beta", "source": "b.docx",
            "file": "b.md", "section": "1", "section_title": "Сроки",
            "parent": "", "part": 0, "text": "Срок рассмотрения обращения составляет десять рабочих дней.",
        }]
        idx_a = rag.Index(ca, np.array([[1.0, 0.0]], dtype=np.float32), {"kb_hash": "ha"}, course_id="alpha")
        idx_b = rag.Index(cb, np.array([[0.0, 1.0]], dtype=np.float32), {"kb_hash": "hb"}, course_id="beta")
        return rag.MultiIndex({"alpha": idx_a, "beta": idx_b})

    def test_search_and_session_course_binding(self):
        mi = self._make_index()
        fake_llm = {
            "evidence": ["Срок рассмотрения обращения составляет десять рабочих дней."],
            "status": "found",
            "answer": "Срок составляет десять рабочих дней.",
            "sources": ["B1 §1"],
        }
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "m.sqlite3"
            with ChatHistory(db) as hist:
                mentor = Mentor(index=mi, history=hist)
                sid = mentor.new_session(course_ids=["beta"])

                with mock.patch("rag.embed", return_value=np.array([[0.0, 1.0]], dtype=np.float32)), \
                     mock.patch("rag._call_llm", return_value=fake_llm):
                    out = mentor.ask("Какой срок рассмотрения?", session_id=sid)

                self.assertEqual(out["result"]["status"], "found")
                self.assertEqual(out["result"]["sources_detail"][0]["course_id"], "beta")
                self.assertEqual(out["result"]["sources_detail"][0]["source"], "b.docx")
                self.assertEqual(mentor.list_courses(), ["alpha", "beta"])

                # Поиск без LLM (BM25 + FTS5)
                res_all = mentor.search("рассмотрения", scope="all", hybrid=False)
                self.assertTrue(res_all["chats"])
                self.assertTrue(res_all["docs"])
                self.assertEqual(res_all["docs"][0]["course_id"], "beta")

                res_docs_alpha = mentor.search("рассмотрения", scope="docs", course_ids=["alpha"], hybrid=False)
                self.assertEqual(res_docs_alpha["docs"], [])

                res_chats = mentor.search("десять", scope="chats", hybrid=False)
                self.assertTrue(res_chats["chats"])
                self.assertEqual(res_chats["docs"], [])

                # Обратная связь и избранное через фасад
                mentor.set_feedback(out["message_id"], -1, reason="Проверить формулировку")
                mentor.add_bookmark(out["message_id"], note="К экзамену")
                self.assertEqual(len(mentor.list_bookmarks()), 1)
                self.assertEqual(hist.feedback_stats()["by_reason"], {"Проверить формулировку": 1})


if __name__ == "__main__":
    unittest.main()
