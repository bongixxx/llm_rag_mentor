import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from server.app import create_app
from server.config import Settings


class TestServerAPI(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        db_path = self.tmp_dir / "test_server.sqlite3"
        storage_dir = self.tmp_dir / "storage"
        self.settings = Settings(
            database_url=f"sqlite:///{db_path.as_posix()}",
            storage_dir=storage_dir,
            jwt_secret="test-secret-key-for-unit-tests-12345",
            jwt_expire_hours=24,
            invite_code="COURSE2026",
            default_teacher_user="teacher",
            default_teacher_password="strong-password-1",
            default_teacher_name="Иван Преподаватель",
            max_upload_mb=5,
        )
        self.app = create_app(self.settings)
        self.client = TestClient(self.app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        self._tmp.cleanup()

    def _login(self, username: str, password: str) -> str:
        r = self.client.post("/api/auth/login", json={"username": username, "password": password})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()["access_token"]

    def _headers(self, token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}"}

    def _register_student(self, username: str = "student1", password: str = "studentpass") -> str:
        r = self.client.post("/api/auth/register", json={
            "username": username,
            "password": password,
            "full_name": "Анна Студент",
            "invite_code": "COURSE2026",
        })
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["access_token"]

    def test_health_and_default_teacher_login(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok", "db": "ok"})

        token = self._login("teacher", "strong-password-1")
        me = self.client.get("/api/auth/me", headers=self._headers(token))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["role"], "teacher")
        self.assertEqual(me.json()["username"], "teacher")

        bad = self.client.post("/api/auth/login", json={"username": "teacher", "password": "wrong"})
        self.assertEqual(bad.status_code, 401)

    def test_student_registration_invite_and_rbac(self):
        # Без инвайт-кода или с неверным кодом -> 403
        r_bad = self.client.post("/api/auth/register", json={
            "username": "s_bad", "password": "password123", "invite_code": "WRONG",
        })
        self.assertEqual(r_bad.status_code, 403)

        # Регистрация всегда создаёт student
        st_token = self._register_student()
        me = self.client.get("/api/auth/me", headers=self._headers(st_token))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["role"], "student")

        # Дубликат логина -> 409
        r_dup = self.client.post("/api/auth/register", json={
            "username": "student1", "password": "password123", "invite_code": "COURSE2026",
        })
        self.assertEqual(r_dup.status_code, 409)

        # Без токена -> 401
        self.assertEqual(self.client.get("/api/courses").status_code, 401)
        # Студент не может создавать курсы и смотреть список пользователей -> 403
        self.assertEqual(
            self.client.post("/api/courses", json={"title": "Тест"}, headers=self._headers(st_token)).status_code,
            403,
        )
        self.assertEqual(
            self.client.get("/api/auth/users", headers=self._headers(st_token)).status_code,
            403,
        )

    def test_courses_files_upload_download_and_security(self):
        t_tok = self._login("teacher", "strong-password-1")
        s_tok = self._register_student()

        # Создание курса с кириллическим названием (авто-слаг)
        rc = self.client.post("/api/courses", json={
            "title": "ИИ в моей профессии",
            "description": "Лабораторные и методички",
        }, headers=self._headers(t_tok))
        self.assertEqual(rc.status_code, 201, rc.text)
        cid = rc.json()["id"]
        self.assertTrue(cid)

        # Запрещённое расширение -> 400
        r_exe = self.client.post(
            f"/api/courses/{cid}/files",
            files={"file": ("malware.exe", b"MZ", "application/octet-stream")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_exe.status_code, 400)

        # Path traversal в имени файла или rel_path -> 400
        r_trav = self.client.post(
            f"/api/courses/{cid}/files",
            files={"file": ("../secret.pdf", b"%PDF-1.4 test", "application/pdf")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_trav.status_code, 400)

        # Корректная загрузка .docx
        payload = b"PK\x03\x04fake-docx-content-for-sha256"
        expected_sha = hashlib.sha256(payload).hexdigest()
        ru = self.client.post(
            f"/api/courses/{cid}/files",
            data={"doc_id": "D02-1", "rel_path": "02_Лабораторные/lab1.docx"},
            files={"file": ("lab1.docx", payload, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(ru.status_code, 201, ru.text)
        fid = ru.json()["id"]
        self.assertEqual(ru.json()["sha256"], expected_sha)

        # Студент может скачать файл, хэш совпадает
        rd = self.client.get(f"/api/courses/{cid}/files/{fid}/download", headers=self._headers(s_tok))
        self.assertEqual(rd.status_code, 200)
        self.assertEqual(hashlib.sha256(rd.content).hexdigest(), expected_sha)

        # Студент не может удалять файл
        self.assertEqual(
            self.client.delete(f"/api/courses/{cid}/files/{fid}", headers=self._headers(s_tok)).status_code,
            403,
        )

        # Преподаватель удаляет файл и курс
        self.assertEqual(
            self.client.delete(f"/api/courses/{cid}/files/{fid}", headers=self._headers(t_tok)).status_code,
            204,
        )
        self.assertEqual(
            self.client.delete(f"/api/courses/{cid}", headers=self._headers(t_tok)).status_code,
            204,
        )
        self.assertEqual(
            self.client.get(f"/api/courses/{cid}", headers=self._headers(s_tok)).status_code,
            404,
        )

    def test_index_bundle_and_sync_manifest(self):
        t_tok = self._login("teacher", "strong-password-1")
        s_tok = self._register_student()

        rc = self.client.post("/api/courses", json={"id": "ai-course", "title": "ИИ курс"}, headers=self._headers(t_tok))
        self.assertEqual(rc.status_code, 201)

        # Не-ZIP отклоняется
        r_bad = self.client.put(
            "/api/courses/ai-course/index-bundle",
            files={"file": ("bundle.zip", b"not-a-zip", "application/zip")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_bad.status_code, 400)

        # ZIP с path traversal отклоняется
        bad_buf = io.BytesIO()
        with zipfile.ZipFile(bad_buf, "w") as zf:
            zf.writestr("../evil.txt", "boom")
        r_evil = self.client.put(
            "/api/courses/ai-course/index-bundle",
            files={"file": ("bundle.zip", bad_buf.getvalue(), "application/zip")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_evil.status_code, 400)

        # Валидный ZIP принимается
        good_buf = io.BytesIO()
        with zipfile.ZipFile(good_buf, "w") as zf:
            zf.writestr("chunks.json", "[]")
            zf.writestr("meta.json", '{"chunks": 42}')
        good_bytes = good_buf.getvalue()
        r_ok = self.client.put(
            "/api/courses/ai-course/index-bundle",
            data={"index_hash": "abc123", "embed_model": "text-embedding-bge-m3", "chunks_count": "42"},
            files={"file": ("bundle.zip", good_bytes, "application/zip")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_ok.status_code, 200, r_ok.text)
        self.assertTrue(r_ok.json()["has_index_bundle"])
        self.assertEqual(r_ok.json()["chunks_count"], 42)

        # sync-manifest и скачивание пакета студентом
        rm = self.client.get("/api/courses/ai-course/sync-manifest", headers=self._headers(s_tok))
        self.assertEqual(rm.status_code, 200)
        self.assertEqual(rm.json()["index_hash"], "abc123")
        self.assertTrue(rm.json()["has_index_bundle"])

        rb = self.client.get("/api/courses/ai-course/index-bundle", headers=self._headers(s_tok))
        self.assertEqual(rb.status_code, 200)
        self.assertEqual(rb.content, good_bytes)

    def test_quiz_bank_drafts_approval_and_student_attempts(self):
        t_tok = self._login("teacher", "strong-password-1")
        s_tok = self._register_student()
        self.client.post("/api/courses", json={"id": "c1", "title": "Курс 1"}, headers=self._headers(t_tok))

        # Преподаватель загружает 2 вопроса: один одобрен, один черновик
        rb = self.client.post("/api/courses/c1/quiz/questions/bulk", json={
            "questions": [
                {
                    "topic": "Безопасность",
                    "doc_id": "D03-01",
                    "source_ref": "D03-01 §2",
                    "question": "Что делать при отклонении на УН-2?",
                    "options": ["Устранить самому", "Сообщить специалисту"],
                    "correct_index": 1,
                    "explanation": "Самостоятельное устранение запрещено.",
                    "evidence": "Сообщить ответственному специалисту.",
                    "is_approved": True,
                },
                {
                    "topic": "Черновая тема",
                    "doc_id": "D03-02",
                    "source_ref": "D03-02 §1",
                    "question": "Черновой вопрос?",
                    "options": ["Да", "Нет"],
                    "correct_index": 0,
                    "explanation": "Проверка черновика.",
                    "is_approved": False,
                },
            ]
        }, headers=self._headers(t_tok))
        self.assertEqual(rb.status_code, 201, rb.text)
        q1_id, q2_id = rb.json()[0]["id"], rb.json()[1]["id"]

        # Студент видит только одобренный вопрос и НЕ видит correct_index/explanation
        rs = self.client.get("/api/courses/c1/quiz/questions", headers=self._headers(s_tok))
        self.assertEqual(rs.status_code, 200)
        self.assertEqual(len(rs.json()), 1)
        self.assertNotIn("correct_index", rs.json()[0])
        self.assertNotIn("explanation", rs.json()[0])

        # Студент не может ответить на черновик -> 404
        self.assertEqual(
            self.client.post(f"/api/quiz/questions/{q2_id}/answer", json={"selected_index": 0}, headers=self._headers(s_tok)).status_code,
            404,
        )

        # Преподаватель одобряет черновик
        rp = self.client.patch(f"/api/quiz/questions/{q2_id}", json={"is_approved": True}, headers=self._headers(t_tok))
        self.assertEqual(rp.status_code, 200)
        self.assertTrue(rp.json()["is_approved"])

        # Темы
        rt = self.client.get("/api/courses/c1/quiz/topics", headers=self._headers(s_tok))
        self.assertEqual(len(rt.json()), 2)

        # Попытки студента: 1 верно, 1 неверно
        a1 = self.client.post(f"/api/quiz/questions/{q1_id}/answer", json={"selected_index": 1}, headers=self._headers(s_tok))
        self.assertEqual(a1.status_code, 200)
        self.assertTrue(a1.json()["is_correct"])
        self.assertEqual(a1.json()["source_ref"], "D03-01 §2")

        a2 = self.client.post(f"/api/quiz/questions/{q2_id}/answer", json={"selected_index": 1}, headers=self._headers(s_tok))
        self.assertFalse(a2.json()["is_correct"])
        self.assertEqual(a2.json()["correct_index"], 0)

        ma = self.client.get("/api/quiz/my-attempts?course_id=c1", headers=self._headers(s_tok))
        self.assertEqual(ma.status_code, 200)
        self.assertEqual(ma.json()["total"], 2)
        self.assertEqual(ma.json()["correct"], 1)
        self.assertAlmostEqual(ma.json()["accuracy"], 0.5)

    def test_feedback_kpi_stats_and_csv_export(self):
        t_tok = self._login("teacher", "strong-password-1")
        s_tok = self._register_student()

        # 4 лайка + 1 дизлайк -> 80% -> kpi_met=True
        for i in range(4):
            r = self.client.post("/api/feedback", json={
                "course_ids": ["ai"],
                "question": f"Вопрос {i}",
                "answer": f"Ответ {i}",
                "status": "found",
                "sources": ["D02-1 §1"],
                "rating": 1,
                "model": "qwen3.5-9b-instruct",
            }, headers=self._headers(s_tok))
            self.assertEqual(r.status_code, 201)

        self.client.post("/api/feedback", json={
            "course_ids": ["ai"],
            "question": "Плохой вопрос",
            "answer": "Ответа нет",
            "status": "not_found",
            "sources": [],
            "rating": -1,
            "reason": "Нет ответа, хотя должен быть",
            "model": "qwen3.5-9b-instruct",
        }, headers=self._headers(s_tok))

        # Студенту статистика и экспорт запрещены
        self.assertEqual(self.client.get("/api/feedback/stats", headers=self._headers(s_tok)).status_code, 403)
        self.assertEqual(self.client.get("/api/feedback/export.csv", headers=self._headers(s_tok)).status_code, 403)

        st = self.client.get("/api/feedback/stats", headers=self._headers(t_tok))
        self.assertEqual(st.status_code, 200)
        data = st.json()
        self.assertEqual(data["total"], 5)
        self.assertEqual(data["positive"], 4)
        self.assertEqual(data["negative"], 1)
        self.assertAlmostEqual(data["accuracy"], 0.8)
        self.assertTrue(data["kpi_met"])
        self.assertEqual(data["by_reason"], {"Нет ответа, хотя должен быть": 1})
        self.assertEqual(data["by_course"]["ai"]["total"], 5)

        csv_resp = self.client.get("/api/feedback/export.csv", headers=self._headers(t_tok))
        self.assertEqual(csv_resp.status_code, 200)
        csv_text = csv_resp.content.decode("utf-8-sig")
        self.assertIn("Нет ответа, хотя должен быть", csv_text)
        self.assertIn("student1", csv_text)


if __name__ == "__main__":
    unittest.main()
