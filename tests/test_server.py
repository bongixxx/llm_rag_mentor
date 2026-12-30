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
            teacher_invite_code="TEACH2026",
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

    def _register_student(
        self,
        username: str = "student1",
        password: str = "studentpass",
        full_name: str = "Анна Студент",
        group: str = "РИ-340912",
    ) -> str:
        r = self.client.post("/api/auth/register", json={
            "username": username,
            "password": password,
            "full_name": full_name,
            "academic_group": group,
            "invite_code": "COURSE2026",
        })
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["access_token"]

    def _enroll_student(self, t_tok: str, course_id: str, username: str = "student1") -> None:
        r = self.client.post(
            f"/api/courses/{course_id}/members",
            json={"usernames": [username]},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r.status_code, 200, r.text)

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

        # Регистрация всегда создаёт student с нормализованной группой
        st_token = self._register_student(group="ри - 340912")
        me = self.client.get("/api/auth/me", headers=self._headers(st_token))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.json()["role"], "student")
        self.assertEqual(me.json()["academic_group"], "РИ-340912")

        # Дубликат логина -> 409
        r_dup = self.client.post("/api/auth/register", json={
            "username": "student1", "password": "password123",
            "full_name": "Дубль", "academic_group": "РИ-340912", "invite_code": "COURSE2026",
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
        self._enroll_student(t_tok, cid, "student1")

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
        self._enroll_student(t_tok, "ai-course", "student1")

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

        # Валидный ZIP принимается и снимает index_stale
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
        self.assertFalse(r_ok.json()["index_stale"])
        self.assertEqual(r_ok.json()["chunks_count"], 42)

        # Загрузка нового файла помечает индекс устаревшим, пересборка сбрасывает флаг
        rf = self.client.post(
            "/api/courses/ai-course/files",
            files={"file": ("extra.docx", b"PK\x03\x04extra", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(rf.status_code, 201, rf.text)
        self.assertTrue(self.client.get("/api/courses/ai-course", headers=self._headers(t_tok)).json()["index_stale"])
        r_ok2 = self.client.put(
            "/api/courses/ai-course/index-bundle",
            data={"index_hash": "abc123", "embed_model": "text-embedding-bge-m3", "chunks_count": "42"},
            files={"file": ("bundle.zip", good_bytes, "application/zip")},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_ok2.status_code, 200)
        self.assertFalse(r_ok2.json()["index_stale"])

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
        self._enroll_student(t_tok, "c1", "student1")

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

    def test_register_roles_groups_and_validation_messages(self):
        # Студент без группы -> 422 со строковым detail
        r_no_group = self.client.post("/api/auth/register", json={
            "username": "s_nogroup", "password": "password123",
            "full_name": "Пётр Петров", "invite_code": "COURSE2026",
        })
        self.assertEqual(r_no_group.status_code, 422)
        self.assertIsInstance(r_no_group.json()["detail"], str)
        self.assertIn("РИ-340912", r_no_group.json()["detail"])

        # Студент без full_name -> 422
        r_no_name = self.client.post("/api/auth/register", json={
            "username": "s_noname", "password": "password123",
            "academic_group": "РИ-340912", "invite_code": "COURSE2026",
        })
        self.assertEqual(r_no_name.status_code, 422)
        self.assertIsInstance(r_no_name.json()["detail"], str)

        # Нормализация длинного тире и регистра
        tok_norm = self._register_student("s_norm", full_name="Мария Иванова", group="РИ–340912")
        me_norm = self.client.get("/api/auth/me", headers=self._headers(tok_norm)).json()
        self.assertEqual(me_norm["academic_group"], "РИ-340912")

        # Недопустимая роль (Pydantic literal_error) -> 422 со строкой
        r_admin = self.client.post("/api/auth/register", json={
            "username": "s_admin", "password": "password123", "role": "admin",
        })
        self.assertEqual(r_admin.status_code, 422)
        self.assertIsInstance(r_admin.json()["detail"], str)

        # Регистрация преподавателя: неверный код -> 403, верный -> 201 (инвайт студента не нужен)
        r_t_bad = self.client.post("/api/auth/register", json={
            "username": "teacher2", "password": "password123",
            "full_name": "Ольга Преподаватель", "role": "teacher", "teacher_code": "WRONG",
        })
        self.assertEqual(r_t_bad.status_code, 403)
        r_t_ok = self.client.post("/api/auth/register", json={
            "username": "teacher2", "password": "password123",
            "full_name": "Ольга Преподаватель", "role": "teacher", "teacher_code": "TEACH2026",
        })
        self.assertEqual(r_t_ok.status_code, 201, r_t_ok.text)
        self.assertEqual(r_t_ok.json()["user"]["role"], "teacher")
        self.assertEqual(r_t_ok.json()["user"]["academic_group"], "")

        # Если TEACHER_INVITE_CODE не задан -> 403
        db2 = self.tmp_dir / "no_tcode.sqlite3"
        app2 = create_app(Settings(
            database_url=f"sqlite:///{db2.as_posix()}",
            storage_dir=self.tmp_dir / "storage2",
            jwt_secret="another-secret-key-for-tests-123456",
            teacher_invite_code="",
        ))
        with TestClient(app2) as c2:
            r_off = c2.post("/api/auth/register", json={
                "username": "teacher_off", "password": "password123",
                "full_name": "Нельзя", "role": "teacher", "teacher_code": "ANY",
            })
            self.assertEqual(r_off.status_code, 403)
            self.assertIn("отключена", r_off.json()["detail"])

    def test_course_enrollment_by_user_and_group(self):
        t_tok = self._login("teacher", "strong-password-1")
        s1_tok = self._register_student("student1", full_name="Анна Смирнова", group="РИ-340912")
        s2_tok = self._register_student("student2", full_name="Борис Волков", group="РИ-340913")

        self.client.post("/api/courses", json={"id": "sec-c", "title": "Секретный курс"}, headers=self._headers(t_tok))
        self.client.post("/api/courses/sec-c/quiz/questions", json={
            "question": "Вопрос?", "options": ["А", "Б"], "correct_index": 0, "is_approved": True,
        }, headers=self._headers(t_tok))

        # До записи студент не видит курс и получает 403
        self.assertEqual(self.client.get("/api/courses", headers=self._headers(s1_tok)).json(), [])
        for path in ("/api/courses/sec-c/sync-manifest", "/api/courses/sec-c/index-bundle",
                     "/api/courses/sec-c/files", "/api/courses/sec-c/quiz/questions"):
            self.assertEqual(self.client.get(path, headers=self._headers(s1_tok)).status_code, 403, path)

        # Поиск по кириллическому ФИО (регистронезависимо) и список групп
        found = self.client.get("/api/auth/users?role=student&q=анна", headers=self._headers(t_tok))
        self.assertEqual(found.status_code, 200)
        self.assertEqual([u["username"] for u in found.json()], ["student1"])
        groups = self.client.get("/api/auth/groups", headers=self._headers(t_tok)).json()
        self.assertEqual({g["group"]: g["students_count"] for g in groups}, {"РИ-340912": 1, "РИ-340913": 1})

        # Личная запись + not_found
        r_add = self.client.post(
            "/api/courses/sec-c/members",
            json={"usernames": ["student1", "nobody"]},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_add.status_code, 200, r_add.text)
        self.assertEqual(r_add.json()["added"], 1)
        self.assertEqual(r_add.json()["not_found"], ["nobody"])
        self.assertEqual([c["id"] for c in self.client.get("/api/courses", headers=self._headers(s1_tok)).json()], ["sec-c"])
        self.assertEqual(self.client.get("/api/courses/sec-c/quiz/questions", headers=self._headers(s1_tok)).status_code, 200)

        # Удаление личной записи снова закрывает доступ
        s1_id = r_add.json()["members"]["students"][0]["id"]
        self.assertEqual(
            self.client.delete(f"/api/courses/sec-c/members/{s1_id}", headers=self._headers(t_tok)).status_code,
            204,
        )
        self.assertEqual(self.client.get("/api/courses/sec-c/files", headers=self._headers(s1_tok)).status_code, 403)

        # Запись группой (с нормализацией)
        r_grp = self.client.post(
            "/api/courses/sec-c/groups",
            json={"group": "ри-340912"},
            headers=self._headers(t_tok),
        )
        self.assertEqual(r_grp.status_code, 200, r_grp.text)
        self.assertEqual(self.client.get("/api/courses/sec-c/files", headers=self._headers(s1_tok)).status_code, 200)
        self.assertEqual(self.client.get("/api/courses/sec-c/files", headers=self._headers(s2_tok)).status_code, 403)

        # Новый студент той же группы сразу получает доступ
        s3_tok = self._register_student("student3", full_name="Вера Козлова", group="РИ-340912")
        self.assertEqual(self.client.get("/api/courses/sec-c/files", headers=self._headers(s3_tok)).status_code, 200)

        # Личная + групповая запись отражаются в GET /members
        self._enroll_student(t_tok, "sec-c", "student1")
        members = self.client.get("/api/courses/sec-c/members", headers=self._headers(t_tok)).json()
        by_name = {s["username"]: s for s in members["students"]}
        self.assertTrue(by_name["student1"]["direct"])
        self.assertEqual(by_name["student1"]["via_groups"], ["РИ-340912"])
        self.assertFalse(by_name["student3"]["direct"])
        self.assertEqual(by_name["student3"]["via_groups"], ["РИ-340912"])

    def test_legacy_db_migration(self):
        import sqlite3

        legacy_db = self.tmp_dir / "legacy.sqlite3"
        conn = sqlite3.connect(legacy_db)
        conn.executescript("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username VARCHAR(64) NOT NULL UNIQUE,
                full_name VARCHAR(160) NOT NULL DEFAULT '',
                password_hash VARCHAR(256) NOT NULL,
                role VARCHAR(16) NOT NULL DEFAULT 'student',
                is_active BOOLEAN NOT NULL DEFAULT 1,
                created_at DATETIME NOT NULL
            );
            CREATE TABLE courses (
                id VARCHAR(64) PRIMARY KEY,
                title VARCHAR(200) NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                created_by INTEGER,
                index_hash VARCHAR(128),
                embed_model VARCHAR(128),
                chunks_count INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            );
        """)
        conn.commit()
        conn.close()

        app_mig = create_app(Settings(
            database_url=f"sqlite:///{legacy_db.as_posix()}",
            storage_dir=self.tmp_dir / "legacy_storage",
            jwt_secret="legacy-secret-key-for-tests-1234567",
            default_teacher_user="teacher",
            default_teacher_password="legacy-password-1",
        ))
        with TestClient(app_mig) as c:
            r = c.post("/api/auth/login", json={"username": "teacher", "password": "legacy-password-1"})
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["user"]["academic_group"], "")


if __name__ == "__main__":
    unittest.main()
