import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np
from fastapi.testclient import TestClient

import rag
from desktop.local_api import create_local_app
from desktop.quiz_gen import generate_quiz_drafts
from desktop.sync import SyncError, sync_course
from server.app import create_app
from server.config import Settings


class _BridgeResponse:
    def __init__(self, r):
        self._r = r
        self.content = r.content
        self.text = r.text
        self.status_code = r.status_code
        self.ok = 200 <= r.status_code < 400

    def json(self):
        return self._r.json()


class TestDesktopApp(unittest.TestCase):
    def _make_index(self) -> rag.MultiIndex:
        chunks = [
            {
                "id": "D02-1:1:0",
                "doc_id": "D02-1",
                "doc_title": "Лабораторная работа 1",
                "course": "ИИ в профессии",
                "course_id": "ai",
                "source": "02_Лабораторные/lab1.docx",
                "file": "D02-1__lab1.md",
                "section": "1",
                "section_title": "Назначение работы",
                "parent": "",
                "part": 0,
                "text": (
                    "Продолжительность лабораторной работы 1 составляет 90 минут. "
                    "Результатом является первая версия карты применения ИИ и протокол проверки трёх ответов помощника."
                ),
            }
        ]
        idx = rag.Index(
            chunks,
            np.array([[1.0, 0.0]], dtype=np.float32),
            {"kb_hash": "h1", "course_id": "ai"},
            course_id="ai",
        )
        return rag.MultiIndex({"ai": idx})

    def test_local_status_settings_and_offline_chat(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            app = create_local_app(
                config_path=tdir / "cfg.json",
                history_path=tdir / "hist.sqlite3",
                courses_dir=tdir / "courses",
                index=self._make_index(),
                frontend_dist=Path(__file__).resolve().parent.parent / "desktop" / "frontend" / "dist",
            )
            with TestClient(app) as client:
                with mock.patch("desktop.local_api._ping_lmstudio", return_value=False), \
                     mock.patch("desktop.local_api._ping_server", return_value=False):
                    st = client.get("/local/status")
                self.assertEqual(st.status_code, 200)
                self.assertEqual(st.json()["loaded_courses"], ["ai"])

                # Сохранение настроек
                put = client.put("/local/settings", json={"server_url": "http://example.local:8000/"})
                self.assertEqual(put.status_code, 200)
                self.assertEqual(put.json()["server_url"], "http://example.local:8000")

                # Офлайн-вход
                off = client.post("/local/auth/offline")
                self.assertEqual(off.status_code, 200)
                self.assertTrue(off.json()["offline_mode"])

                # Запрос в чат (подмена embed и _call_llm)
                fake_llm = {
                    "evidence": ["Продолжительность лабораторной работы 1 составляет 90 минут."],
                    "status": "found",
                    "answer": "Лабораторная работа 1 длится 90 минут.",
                    "sources": ["D02-1 §1"],
                }
                with mock.patch("rag.embed", return_value=np.array([[1.0, 0.0]], dtype=np.float32)), \
                     mock.patch("rag._call_llm", return_value=fake_llm):
                    ans = client.post("/local/chat/ask", json={
                        "question": "Сколько длится лабораторная работа 1?",
                        "course_ids": ["ai"],
                    })
                self.assertEqual(ans.status_code, 200, ans.text)
                data = ans.json()
                self.assertEqual(data["result"]["status"], "found")
                msg_id = data["message_id"]
                sid = data["session_id"]

                # Панель «Источник»
                src = client.get("/local/source", params={"chunk_id": "D02-1:1:0", "course_id": "ai"})
                self.assertEqual(src.status_code, 200)
                self.assertEqual(src.json()["doc_title"], "Лабораторная работа 1")
                self.assertEqual(len(src.json()["sections"]), 1)

                # Закладка и поиск
                bm = client.post("/local/bookmarks", json={"message_id": msg_id, "note": "Важно"})
                self.assertEqual(bm.status_code, 200)
                self.assertEqual(len(client.get("/local/bookmarks").json()), 1)

                sr = client.get("/local/search", params={"q": "лабораторн", "scope": "all"})
                self.assertEqual(sr.status_code, 200)
                self.assertTrue(sr.json()["chats"])
                self.assertTrue(sr.json()["docs"])

                # Локальный отзыв без сервера не падает
                fb = client.post("/local/feedback", json={
                    "message_id": msg_id, "rating": -1, "reason": "Неполный ответ",
                })
                self.assertEqual(fb.status_code, 200)
                self.assertFalse(fb.json()["synced_to_server"])

                # Удаление сессии
                self.assertEqual(client.delete(f"/local/sessions/{sid}").status_code, 200)
                self.assertEqual(client.get("/local/bookmarks").json(), [])

    def test_sync_course_bundle_and_feedback_forwarding(self):
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            srv_settings = Settings(
                database_url=f"sqlite:///{(tdir / 'srv.sqlite3').as_posix()}",
                storage_dir=tdir / "srv_storage",
                jwt_secret="bridge-secret-1234567890-abcdef-32bytes",
                default_teacher_user="teacher",
                default_teacher_password="password123",
            )
            srv_app = create_app(srv_settings)

            with TestClient(srv_app) as srv_client:
                def bridge_req(method, _server_url, path, token=None, timeout=30, **kwargs):
                    headers = dict(kwargs.pop("headers", {}) or {})
                    if token:
                        headers["Authorization"] = f"Bearer {token}"
                    r = srv_client.request(method, path, headers=headers, **kwargs)
                    if r.status_code >= 400:
                        raise SyncError(r.text, r.status_code)
                    return _BridgeResponse(r)

                # Логинимся учителем и создаём курс с index_bundle.zip
                tok = srv_client.post("/api/auth/login", json={
                    "username": "teacher", "password": "password123"
                }).json()["access_token"]
                srv_client.post(
                    "/api/courses",
                    json={"id": "synced-ai", "title": "Синхронизированный курс"},
                    headers={"Authorization": f"Bearer {tok}"},
                )
                chunks = [{
                    "id": "S1:1:0", "doc_id": "S1", "doc_title": "Лекция 1",
                    "course": "Синхронизированный курс", "course_id": "synced-ai",
                    "source": "lec1.pdf", "file": "S1.md", "section": "1",
                    "section_title": "Введение", "parent": "", "part": 0,
                    "text": "Индекс успешно синхронизирован с удалённого сервера.",
                }]
                emb = np.array([[1.0, 0.0]], dtype=np.float32)
                emb_buf = io.BytesIO()
                np.save(emb_buf, emb)
                zbuf = io.BytesIO()
                with zipfile.ZipFile(zbuf, "w") as zf:
                    zf.writestr("index/chunks.json", json.dumps(chunks, ensure_ascii=False))
                    zf.writestr("index/embeddings.npy", emb_buf.getvalue())
                    zf.writestr("index/meta.json", json.dumps({"kb_hash": "h99", "embed_model": "text-embedding-bge-m3", "chunks": 1}))

                srv_client.put(
                    "/api/courses/synced-ai/index-bundle",
                    data={"index_hash": "h99", "embed_model": "text-embedding-bge-m3", "chunks_count": "1"},
                    files={"file": ("bundle.zip", zbuf.getvalue(), "application/zip")},
                    headers={"Authorization": f"Bearer {tok}"},
                )

                # Десктоп синхронизирует курс и отправляет фидбэк на сервер
                local_courses = tdir / "local_courses"
                desk_app = create_local_app(
                    config_path=tdir / "desk_cfg.json",
                    history_path=tdir / "desk_hist.sqlite3",
                    courses_dir=local_courses,
                    frontend_dist=Path(__file__).resolve().parent.parent / "desktop" / "frontend" / "dist",
                    request_fn=bridge_req,
                )
                with TestClient(desk_app) as d_client:
                    login = d_client.post("/local/auth/login", json={
                        "username": "teacher", "password": "password123", "server_url": "http://test"
                    })
                    self.assertEqual(login.status_code, 200)

                    sync_res = d_client.post("/local/courses/synced-ai/sync")
                    self.assertEqual(sync_res.status_code, 200, sync_res.text)
                    self.assertTrue(sync_res.json()["updated_index"])
                    self.assertIn("synced-ai", d_client.get("/local/status").json()["loaded_courses"])

                    fake_llm = {
                        "evidence": ["Индекс успешно синхронизирован с удалённого сервера."],
                        "status": "found",
                        "answer": "Индекс синхронизирован.",
                        "sources": ["S1 §1"],
                    }
                    with mock.patch("rag.embed", return_value=np.array([[1.0, 0.0]], dtype=np.float32)), \
                         mock.patch("rag._call_llm", return_value=fake_llm):
                        ans = d_client.post("/local/chat/ask", json={
                            "question": "Что с индексом?",
                            "course_ids": ["synced-ai"],
                        })
                    self.assertEqual(ans.status_code, 200, ans.text)
                    fb = d_client.post("/local/feedback", json={
                        "message_id": ans.json()["message_id"], "rating": 1,
                    })
                    self.assertEqual(fb.status_code, 200)
                    self.assertTrue(fb.json()["synced_to_server"])

                    stats = d_client.get("/local/teacher/feedback/stats")
                    self.assertEqual(stats.status_code, 200)
                    self.assertEqual(stats.json()["total"], 1)
                    self.assertTrue(stats.json()["kpi_met"])

                    # После синхронизации update_available == False
                    clist = d_client.get("/local/courses").json()
                    citem = next(c for c in clist if c["id"] == "synced-ai")
                    self.assertFalse(citem["update_available"])

                    # После обновления бандла на сервере update_available == True
                    srv_client.put(
                        "/api/courses/synced-ai/index-bundle",
                        data={"index_hash": "h100", "embed_model": "text-embedding-bge-m3", "chunks_count": "1"},
                        files={"file": ("bundle.zip", zbuf.getvalue(), "application/zip")},
                        headers={"Authorization": f"Bearer {tok}"},
                    )
                    clist2 = d_client.get("/local/courses").json()
                    citem2 = next(c for c in clist2 if c["id"] == "synced-ai")
                    self.assertTrue(citem2["update_available"])

    def test_quiz_generator_filters_ungrounded(self):
        chunks = [
            {
                "doc_id": "D1",
                "doc_title": "Учебный документ",
                "section": "1",
                "section_title": "Диапазоны",
                "text": (
                    "Расход на табло в нормальном сценарии составляет от 18 до 24 л/мин включительно. "
                    "Давление на табло находится в пределах от 0,20 до 0,35 МПа включительно. "
                    "Все остальные параметры оценивает ответственный специалист."
                ),
            },
            {
                "doc_id": "D2",
                "doc_title": "Другой документ",
                "section": "2",
                "section_title": "Правила",
                "text": (
                    "При обнаружении любого отклонения наблюдатель обязан немедленно сообщить ответственному "
                    "специалисту и прекратить учебное наблюдение до получения дальнейших указаний."
                ),
            },
        ]

        def fake_llm(chunk, _model):
            if chunk["doc_id"] == "D1":
                return {
                    "topic": "Диапазоны",
                    "question": "Какой расход соответствует нормальному сценарию?",
                    "options": ["10–15 л/мин", "18–24 л/мин", "30–40 л/мин"],
                    "correct_index": 1,
                    "explanation": "Диапазон указан в документе.",
                    "evidence": "Расход на табло в нормальном сценарии составляет от 18 до 24 л/мин включительно.",
                }
            return {
                "topic": "Галлюцинация",
                "question": "Какой цвет кнопки стоп?",
                "options": ["Синий", "Красный"],
                "correct_index": 1,
                "explanation": "Выдумано.",
                "evidence": "Кнопка аварийной остановки окрашена в ярко-красный цвет.",
            }

        drafts = generate_quiz_drafts(chunks, max_questions=5, llm_fn=fake_llm)
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]["doc_id"], "D1")
        self.assertFalse(drafts[0]["is_approved"])

    def test_frontend_dist_served(self):
        dist = Path(__file__).resolve().parent.parent / "desktop" / "frontend" / "dist"
        self.assertTrue((dist / "index.html").exists(), "Собранный dist/index.html не найден")
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            app = create_local_app(
                config_path=tdir / "cfg.json",
                history_path=tdir / "hist.sqlite3",
                courses_dir=tdir / "courses",
                frontend_dist=dist,
            )
            with TestClient(app) as client:
                r = client.get("/")
                self.assertEqual(r.status_code, 200)
                self.assertIn("Аргумент", r.text)

    def test_bundle_defaults_json_loaded(self):
        import config as C
        from desktop.config_store import DesktopConfigStore

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            (tdir / "desktop_defaults.json").write_text(
                json.dumps({"server_url": "https://mentor.example.org/"}),
                encoding="utf-8",
            )
            cfg_file = tdir / "desktop_config.json"
            with mock.patch.object(C, "BUNDLE_DIR", tdir):
                store = DesktopConfigStore(cfg_file)
                self.assertEqual(store.public_settings()["server_url"], "https://mentor.example.org/")
                # Сохранённое пользователем значение должно иметь приоритет над вшитым
                store.update(server_url="https://custom.example.org/")
                store2 = DesktopConfigStore(cfg_file)
                self.assertEqual(store2.public_settings()["server_url"], "https://custom.example.org")

    def test_readable_errors_and_embed_model_mismatch(self):
        import requests
        from desktop.sync import _extract_detail

        # _extract_detail для списка ошибок Pydantic и HTML-ответа туннеля
        r_list = requests.Response()
        r_list.status_code = 422
        r_list._content = json.dumps({
            "detail": [{"type": "missing", "loc": ["body", "academic_group"], "msg": "Field required"}]
        }).encode("utf-8")
        msg_list = _extract_detail(r_list)
        self.assertIn("Академическая группа", msg_list)
        self.assertNotIn("{", msg_list)
        self.assertNotIn("'type'", msg_list)

        r_html = requests.Response()
        r_html.status_code = 502
        r_html._content = b"<html><body>Bad Gateway</body></html>"
        msg_html = _extract_detail(r_html)
        self.assertIn("502", msg_html)
        self.assertNotIn("<html", msg_html)

        # rag._post достаёт error.message из JSON ответа LM Studio
        fake_resp = requests.Response()
        fake_resp.status_code = 400
        fake_resp._content = json.dumps({"error": {"message": "Model not loaded"}}).encode("utf-8")
        with mock.patch("rag.requests.post", return_value=fake_resp):
            with self.assertRaises(rag.RAGError) as ctx:
                rag._post("/embeddings", {"model": "m", "input": ["hi"]})
        self.assertIn("Model not loaded", str(ctx.exception))
        self.assertNotIn('{"error"', str(ctx.exception))

        # Невалидный запрос на /local/auth/register -> 422 со строкой detail
        # Несовпадение embed_model индекса -> 409
        other_idx = self._make_index()
        other_idx.indexes["ai"].meta["embed_model"] = "other-embed-model"
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            app = create_local_app(
                config_path=tdir / "cfg.json",
                history_path=tdir / "hist.sqlite3",
                courses_dir=tdir / "courses",
                index=other_idx,
            )
            with TestClient(app) as client:
                r_bad = client.post("/local/auth/register", json={"username": "u1"})
                self.assertEqual(r_bad.status_code, 422)
                self.assertIsInstance(r_bad.json()["detail"], str)
                self.assertNotIn("{", r_bad.json()["detail"])

                r_mm = client.post("/local/chat/ask", json={"question": "Привет?", "course_ids": ["ai"]})
                self.assertEqual(r_mm.status_code, 409)
                self.assertIn("other-embed-model", r_mm.json()["detail"])


if __name__ == "__main__":
    unittest.main()
