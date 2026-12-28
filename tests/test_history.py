import tempfile
import unittest
from pathlib import Path

from history import ChatHistory


class TestChatHistory(unittest.TestCase):
    def test_sessions_messages_feedback_and_cascade(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "hist.sqlite3"
            with ChatHistory(db) as h:
                sid = h.new_session()
                res1 = {"status": "found", "sources_pretty": ["«Лаб 1», §1 «Назначение»"], "flags": [], "top_score": 0.72}
                _, a1 = h.add_exchange(sid, "Сколько длится лабораторная работа 1?", "90 минут.", res1)
                res2 = {"status": "not_found", "sources_pretty": [], "flags": [], "top_score": 0.15}
                _, a2 = h.add_exchange(sid, "Какая погода завтра?", "Ответа нет.", res2)
                h.add_exchange(sid, "А какой результат работы?", "Карта применения ИИ.", res1)

                sessions = h.list_sessions()
                self.assertEqual(len(sessions), 1)
                self.assertEqual(sessions[0]["id"], sid)
                self.assertEqual(sessions[0]["message_count"], 6)
                self.assertTrue(sessions[0]["title"].startswith("Сколько длится"))

                self.assertEqual(
                    h.recent_user_questions(sid, 2),
                    ["Какая погода завтра?", "А какой результат работы?"],
                )

                h.set_feedback(a1, 1)
                h.set_feedback(a2, -1)
                stats = h.feedback_stats()
                self.assertEqual(stats["total_answers"], 3)
                self.assertEqual(stats["rated"], 2)
                self.assertEqual(stats["positive"], 1)
                self.assertEqual(stats["negative"], 1)
                self.assertAlmostEqual(stats["accuracy"], 0.5)

                md = h.export_markdown(sid)
                self.assertIn("90 минут.", md)
                self.assertIn("верно (+1)", md)

                h.delete_session(sid)
                self.assertEqual(h.list_sessions(), [])
                self.assertEqual(h.get_messages(sid), [])
                self.assertEqual(h.feedback_stats()["total_answers"], 0)


if __name__ == "__main__":
    unittest.main()
