import sqlite3
import tempfile
import unittest
from pathlib import Path

from history import ChatHistory


class TestChatHistory(unittest.TestCase):
    def test_sessions_messages_feedback_and_cascade(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "hist.sqlite3"
            with ChatHistory(db) as h:
                sid = h.new_session(course_ids=["alpha", "beta"])
                sess = h.get_session(sid)
                self.assertEqual(sess["course_ids"], ["alpha", "beta"])

                res1 = {"status": "found", "sources_pretty": ["«Лаб 1», §1 «Назначение»"], "flags": [], "top_score": 0.72}
                _, a1 = h.add_exchange(sid, "Сколько длится лабораторная работа 1?", "90 минут.", res1)
                res2 = {"status": "not_found", "sources_pretty": [], "flags": [], "top_score": 0.15}
                _, a2 = h.add_exchange(sid, "Какая погода завтра?", "Ответа нет.", res2)
                h.add_exchange(sid, "А какой результат работы?", "Карта применения ИИ.", res1)

                sessions = h.list_sessions()
                self.assertEqual(len(sessions), 1)
                self.assertEqual(sessions[0]["id"], sid)
                self.assertEqual(sessions[0]["message_count"], 6)
                self.assertEqual(sessions[0]["course_ids"], ["alpha", "beta"])
                self.assertTrue(sessions[0]["title"].startswith("Сколько длится"))

                self.assertEqual(
                    h.recent_user_questions(sid, 2),
                    ["Какая погода завтра?", "А какой результат работы?"],
                )

                h.set_feedback(a1, 1)
                h.set_feedback(a2, -1, reason="Нет ответа, хотя должен быть")
                stats = h.feedback_stats()
                self.assertEqual(stats["total_answers"], 3)
                self.assertEqual(stats["rated"], 2)
                self.assertEqual(stats["positive"], 1)
                self.assertEqual(stats["negative"], 1)
                self.assertAlmostEqual(stats["accuracy"], 0.5)
                self.assertEqual(stats["by_reason"], {"Нет ответа, хотя должен быть": 1})

                fb = h.list_feedback(value=-1)
                self.assertEqual(len(fb), 1)
                self.assertEqual(fb[0]["question"], "Какая погода завтра?")
                self.assertEqual(fb[0]["feedback_reason"], "Нет ответа, хотя должен быть")

                # Избранное
                h.add_bookmark(a1, note="Важно для защиты")
                self.assertTrue(h.is_bookmarked(a1))
                bms = h.list_bookmarks()
                self.assertEqual(len(bms), 1)
                self.assertEqual(bms[0]["note"], "Важно для защиты")
                self.assertEqual(bms[0]["question"], "Сколько длится лабораторная работа 1?")
                # upsert заметки
                h.add_bookmark(a1, note="Обновлённая заметка")
                self.assertEqual(h.list_bookmarks()[0]["note"], "Обновлённая заметка")
                msgs = h.get_messages(sid)
                self.assertTrue(next(m for m in msgs if m["id"] == a1)["bookmarked"])
                h.remove_bookmark(a1)
                self.assertFalse(h.is_bookmarked(a1))
                h.add_bookmark(a1, note="Для проверки каскада")

                # FTS5 поиск, включая спецсимволы
                found = h.search_messages("лабораторная")
                self.assertTrue(found)
                self.assertTrue(any("<mark>" in m["snippet"] for m in found))
                found_special = h.search_messages('"? (карта) - :"')
                self.assertTrue(found_special)

                md = h.export_markdown(sid)
                self.assertIn("90 минут.", md)
                self.assertIn("верно (+1)", md)
                self.assertIn("Нет ответа, хотя должен быть", md)

                # Каскадное удаление должно очищать и messages, и bookmarks, и FTS5
                h.delete_session(sid)
                self.assertEqual(h.list_sessions(), [])
                self.assertEqual(h.get_messages(sid), [])
                self.assertEqual(h.list_bookmarks(), [])
                self.assertEqual(h.search_messages("лабораторная"), [])
                self.assertEqual(h.feedback_stats()["total_answers"], 0)

    def test_migration_v1_to_v2(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "v1.sqlite3"
            conn = sqlite3.connect(str(db))
            conn.executescript(
                """
                CREATE TABLE sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    status TEXT,
                    sources TEXT,
                    meta TEXT,
                    feedback INTEGER CHECK (feedback IN (-1, 1) OR feedback IS NULL)
                );
                INSERT INTO sessions VALUES ('s1', 'Старый чат', '2026-01-01T10:00:00+05:00', '2026-01-01T10:00:00+05:00', 0);
                INSERT INTO messages (session_id, role, content, created_at, status, sources, meta, feedback)
                    VALUES ('s1', 'user', 'Что такое установка УН-2?', '2026-01-01T10:00:00+05:00', NULL, NULL, NULL, NULL);
                INSERT INTO messages (session_id, role, content, created_at, status, sources, meta, feedback)
                    VALUES ('s1', 'assistant', 'Учебный макет насосной установки.', '2026-01-01T10:00:05+05:00', 'found', '[]', '{}', 1);
                PRAGMA user_version = 1;
                """
            )
            conn.commit()
            conn.close()

            with ChatHistory(db) as h:
                sess = h.get_session("s1")
                self.assertEqual(sess["title"], "Старый чат")
                self.assertEqual(sess["course_ids"], [])
                msgs = h.get_messages("s1")
                self.assertEqual(len(msgs), 2)
                self.assertIsNone(msgs[1]["feedback_reason"])
                self.assertFalse(msgs[1]["bookmarked"])
                # FTS5 должен быть пересобран и находить старые сообщения
                hits = h.search_messages("макет")
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0]["session_id"], "s1")


if __name__ == "__main__":
    unittest.main()
