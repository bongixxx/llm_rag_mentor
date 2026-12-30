"""Локальный FastAPI-бэкенд десктопного приложения «Аргумент» (pywebview + React)."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import requests
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

import config as C
import rag
from history import ChatHistory
from mentor import Mentor

from .config_store import DesktopConfigStore
from .errors import format_validation_errors
from .quiz_gen import generate_quiz_drafts
from .sync import (
    SyncError,
    build_and_upload_course_bundle,
    download_course_file,
    remote_request,
    sync_course,
)

DEFAULT_FRONTEND_DIST = C.BUNDLE_DIR / "desktop" / "frontend" / "dist"


# ------------------------------------------------------------ request models

class SettingsUpdate(BaseModel):
    server_url: str | None = None
    lmstudio_url: str | None = None
    llm_model: str | None = None
    embed_model: str | None = None


class LoginIn(BaseModel):
    username: str
    password: str
    server_url: str | None = None


class RegisterIn(BaseModel):
    username: str
    password: str
    full_name: str = ""
    role: str = "student"
    academic_group: str = ""
    invite_code: str | None = None
    teacher_code: str | None = None
    server_url: str | None = None


class SessionCreateIn(BaseModel):
    title: str | None = None
    course_ids: list[str] | None = None


class SessionPatchIn(BaseModel):
    title: str | None = None
    course_ids: list[str] | None = None
    archived: bool | None = None


class AskIn(BaseModel):
    question: str = Field(min_length=1)
    session_id: str | None = None
    course_ids: list[str] | None = None


class FeedbackIn(BaseModel):
    message_id: int
    rating: int
    reason: str | None = None


class BookmarkIn(BaseModel):
    message_id: int
    note: str | None = None


class QuizAnswerIn(BaseModel):
    selected_index: int = Field(ge=0)


class QuizGenerateIn(BaseModel):
    max_questions: int = Field(default=5, ge=1, le=20)


# ------------------------------------------------------------ helpers

def _ping_lmstudio(url: str) -> bool:
    try:
        r = requests.get(f"{url.rstrip('/')}/models", timeout=2)
        return r.ok
    except requests.RequestException:
        return False


def _ping_server(url: str) -> bool:
    try:
        r = requests.get(f"{url.rstrip('/')}/api/health", timeout=2)
        return r.ok
    except requests.RequestException:
        return False


def _open_with_os(path: Path) -> None:
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(path)])
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except OSError:
        pass


def _handle_sync_error(e: SyncError) -> HTTPException:
    return HTTPException(status_code=e.status_code, detail=str(e))


def _load_index_safe(courses_dir: Path) -> rag.MultiIndex | None:
    try:
        return rag.MultiIndex.load_courses(courses_dir=courses_dir, fallback_default=True)
    except rag.RAGError:
        return None


def _read_local_index_hash(course_dir: Path) -> str:
    meta_file = course_dir / "index" / "meta.json"
    if not meta_file.exists():
        return ""
    try:
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return str(data.get("index_hash") or data.get("kb_hash") or "")
    except (json.JSONDecodeError, OSError):
        pass
    return ""


def _check_embed_model_compat(idx: rag.Index | rag.MultiIndex, course_ids: list[str] | None = None) -> None:
    if isinstance(idx, rag.MultiIndex):
        target_ids = course_ids if course_ids else list(idx.indexes.keys())
        pairs = [(cid, idx.indexes[cid]) for cid in target_ids if cid in idx.indexes]
    else:
        pairs = [(getattr(idx, "course_id", "default"), idx)]
    for cid, ix in pairs:
        m = str((getattr(ix, "meta", None) or {}).get("embed_model") or "").strip()
        if m and m != C.EMBED_MODEL:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"Курс «{cid}» проиндексирован моделью {m}, а в настройках выбрана {C.EMBED_MODEL}. "
                    f"Загрузите {m} в LM Studio и укажите её в Настройках."
                ),
            )


def _read_local_course_meta(cdir: Path) -> dict[str, Any]:
    meta_file = cdir / "course.json"
    if meta_file.exists():
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("course"), dict):
                return data["course"]
        except (json.JSONDecodeError, OSError):
            pass
    return {"id": cdir.name, "title": cdir.name, "description": ""}


def create_local_app(
    config_path: Path | str | None = None,
    history_path: Path | str | None = None,
    courses_dir: Path | str | None = None,
    index: rag.Index | rag.MultiIndex | None = None,
    frontend_dist: Path | str | None = None,
    request_fn=remote_request,
) -> FastAPI:
    cfg = DesktopConfigStore(config_path)
    hist = ChatHistory(history_path if history_path is not None else C.HISTORY_DB)
    cdir = Path(courses_dir) if courses_dir is not None else C.COURSES_DIR
    dist = Path(frontend_dist) if frontend_dist is not None else DEFAULT_FRONTEND_DIST

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        hist.close()

    app = FastAPI(title="Аргумент — локальный API", version="0.3.0", lifespan=lifespan)
    logger = logging.getLogger("argument")

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={"detail": format_validation_errors(list(exc.errors()))},
        )

    @app.exception_handler(Exception)
    async def _unhandled_exception_handler(request: Request, exc: Exception):
        logger.exception("Необработанная ошибка в %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": f"Внутренняя ошибка приложения: {exc}. Подробности в журнале argument.log."},
        )

    app.state.cfg = cfg
    app.state.history = hist
    app.state.courses_dir = cdir
    app.state.index = index if index is not None else _load_index_safe(cdir)
    app.state.custom_index = index is not None
    app.state.request_fn = request_fn

    def _reload_index() -> None:
        if not app.state.custom_index:
            app.state.index = _load_index_safe(cdir)

    def _token() -> str:
        return str(cfg.get("auth_token") or "")

    def _server_url() -> str:
        return str(cfg.get("server_url") or "http://localhost:8000")

    def _require_auth() -> str:
        tok = _token()
        if not tok:
            raise HTTPException(status_code=401, detail="Требуется вход на сервер.")
        return tok

    def _require_teacher() -> str:
        tok = _require_auth()
        user = cfg.get("user") or {}
        if user.get("role") != "teacher":
            raise HTTPException(status_code=403, detail="Доступно только преподавателю.")
        return tok

    # ------------------------------------------------------------ status/settings

    @app.get("/local/health")
    def local_health():
        return {"status": "ok"}

    @app.get("/local/status")
    def local_status():
        idx = app.state.index
        loaded = (
            idx.course_ids if isinstance(idx, rag.MultiIndex)
            else ([idx.course_id] if idx is not None else [])
        )
        return {
            "lmstudio_ok": _ping_lmstudio(str(cfg.get("lmstudio_url") or C.LMSTUDIO_URL)),
            "server_ok": _ping_server(_server_url()),
            "server_url": _server_url(),
            "user": cfg.get("user"),
            "offline_mode": bool(cfg.get("offline_mode")),
            "has_token": bool(_token()),
            "loaded_courses": loaded,
            "settings": cfg.public_settings(),
        }

    @app.get("/local/settings")
    def get_settings():
        return cfg.public_settings()

    @app.put("/local/settings")
    def update_settings(body: SettingsUpdate):
        cfg.update(
            server_url=body.server_url,
            lmstudio_url=body.lmstudio_url,
            llm_model=body.llm_model,
            embed_model=body.embed_model,
        )
        return cfg.public_settings()

    # ------------------------------------------------------------ auth

    @app.post("/local/auth/login")
    def auth_login(body: LoginIn):
        if body.server_url:
            cfg.update(server_url=body.server_url)
        try:
            r = app.state.request_fn(
                "POST", _server_url(), "/api/auth/login",
                json={"username": body.username, "password": body.password},
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        data = r.json()
        cfg.update(auth_token=data["access_token"], user=data["user"], offline_mode=False)
        return {"user": data["user"], "offline_mode": False}

    @app.post("/local/auth/register")
    def auth_register(body: RegisterIn):
        if body.server_url:
            cfg.update(server_url=body.server_url)
        try:
            r = app.state.request_fn(
                "POST", _server_url(), "/api/auth/register",
                json={
                    "username": body.username,
                    "password": body.password,
                    "full_name": body.full_name,
                    "role": body.role,
                    "academic_group": body.academic_group,
                    "invite_code": body.invite_code,
                    "teacher_code": body.teacher_code,
                },
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        data = r.json()
        cfg.update(auth_token=data["access_token"], user=data["user"], offline_mode=False)
        return {"user": data["user"], "offline_mode": False}

    @app.post("/local/auth/offline")
    def auth_offline():
        user = {"id": 0, "username": "local", "full_name": "Локальный режим", "role": "student"}
        cfg.update(auth_token="", user=user, offline_mode=True)
        return {"user": user, "offline_mode": True}

    @app.post("/local/auth/logout")
    def auth_logout():
        cfg.update(auth_token="", user=None, offline_mode=False)
        return {"ok": True}

    # ------------------------------------------------------------ courses

    @app.get("/local/courses")
    def list_courses():
        merged: dict[str, dict[str, Any]] = {}
        idx = app.state.index
        loaded_ids = set(
            idx.course_ids if isinstance(idx, rag.MultiIndex)
            else ([idx.course_id] if idx is not None else [])
        )

        # Локальные курсы из courses_dir
        if cdir.exists():
            for sub in sorted(cdir.iterdir()):
                if not sub.is_dir():
                    continue
                meta = _read_local_course_meta(sub)
                has_local = (sub / "index" / "chunks.json").exists()
                merged[sub.name] = {
                    "id": sub.name,
                    "title": meta.get("title") or sub.name,
                    "description": meta.get("description") or "",
                    "files_count": meta.get("files_count", 0),
                    "approved_quiz_count": meta.get("approved_quiz_count", 0),
                    "chunks_count": meta.get("chunks_count", 0),
                    "has_index_bundle": bool(meta.get("has_index_bundle", False)),
                    "has_local_index": has_local,
                    "update_available": False,
                    "synced": has_local,
                    "remote": False,
                }

        if "default" in loaded_ids and "default" not in merged:
            merged["default"] = {
                "id": "default",
                "title": "Локальный курс (index/)",
                "description": "Индекс из локальной папки index/",
                "files_count": len(list(C.KB_DIR.glob("*.md"))) if C.KB_DIR.exists() else 0,
                "approved_quiz_count": 0,
                "chunks_count": idx.meta.get("chunks", 0) if idx is not None else 0,
                "has_index_bundle": False,
                "has_local_index": True,
                "update_available": False,
                "synced": True,
                "remote": False,
            }

        # Удалённые курсы с сервера (если есть токен)
        tok = _token()
        if tok:
            try:
                remote_list = app.state.request_fn("GET", _server_url(), "/api/courses", token=tok).json()
                for rc in remote_list:
                    cid = rc["id"]
                    local_has = (cdir / cid / "index" / "chunks.json").exists()
                    local_hash = _read_local_index_hash(cdir / cid) if local_has else ""
                    remote_hash = str(rc.get("index_hash") or "")
                    update_available = bool(
                        local_has
                        and rc.get("has_index_bundle")
                        and remote_hash
                        and local_hash != remote_hash
                    )
                    merged[cid] = {
                        **rc,
                        "has_local_index": local_has,
                        "update_available": update_available,
                        "synced": local_has and not update_available,
                        "remote": True,
                    }
            except SyncError:
                pass

        return sorted(merged.values(), key=lambda x: (not x["has_local_index"], x["title"].lower()))

    @app.post("/local/courses/{course_id}/sync")
    def sync_single_course(course_id: str):
        tok = _require_auth()
        try:
            res = sync_course(course_id, _server_url(), tok, courses_dir=cdir, request_fn=app.state.request_fn)
        except SyncError as e:
            raise _handle_sync_error(e)
        _reload_index()
        return res

    @app.get("/local/courses/{course_id}/files")
    def list_course_files(course_id: str):
        tok = _token()
        if tok:
            try:
                return app.state.request_fn(
                    "GET", _server_url(), f"/api/courses/{course_id}/files", token=tok
                ).json()
            except SyncError as e:
                raise _handle_sync_error(e)
        meta_file = cdir / course_id / "course.json"
        if meta_file.exists():
            try:
                return json.loads(meta_file.read_text(encoding="utf-8")).get("files", [])
            except (json.JSONDecodeError, OSError):
                pass
        return []

    @app.post("/local/courses/{course_id}/files/{file_id}/open")
    def open_course_file(course_id: str, file_id: int):
        tok = _require_auth()
        try:
            files = app.state.request_fn(
                "GET", _server_url(), f"/api/courses/{course_id}/files", token=tok
            ).json()
            target_meta = next((f for f in files if int(f["id"]) == file_id), None)
            if not target_meta:
                raise HTTPException(status_code=404, detail="Файл не найден.")
            path = download_course_file(
                course_id, file_id, target_meta["filename"],
                _server_url(), tok, courses_dir=cdir, request_fn=app.state.request_fn,
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        _open_with_os(path)
        return {"ok": True, "path": str(path), "filename": target_meta["filename"]}

    # ------------------------------------------------------------ sessions / chat

    @app.get("/local/sessions")
    def list_sessions():
        return hist.list_sessions(limit=100)

    @app.post("/local/sessions")
    def create_session(body: SessionCreateIn):
        sid = hist.new_session(title=body.title, course_ids=body.course_ids)
        return hist.get_session(sid)

    @app.patch("/local/sessions/{session_id}")
    def patch_session(session_id: str, body: SessionPatchIn):
        if body.title is not None:
            hist.rename_session(session_id, body.title)
        if body.course_ids is not None:
            hist.set_session_courses(session_id, body.course_ids)
        if body.archived is not None:
            hist.archive_session(session_id, body.archived)
        sess = hist.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Сессия не найдена.")
        return sess

    @app.delete("/local/sessions/{session_id}")
    def delete_session(session_id: str):
        hist.delete_session(session_id)
        return {"ok": True}

    @app.get("/local/sessions/{session_id}/messages")
    def get_session_messages(session_id: str):
        sess = hist.get_session(session_id)
        if not sess:
            raise HTTPException(status_code=404, detail="Сессия не найдена.")
        return {"session": sess, "messages": hist.get_messages(session_id)}

    @app.post("/local/chat/ask")
    def chat_ask(body: AskIn):
        if app.state.index is None:
            _reload_index()
        if app.state.index is None:
            raise HTTPException(
                status_code=400,
                detail="Нет локальных индексов курсов. Синхронизируйте курс или выполните build_index.py.",
            )
        _check_embed_model_compat(app.state.index, body.course_ids)
        mentor = Mentor(index=app.state.index, history=hist)
        try:
            out = mentor.ask(
                body.question.strip(),
                session_id=body.session_id,
                course_ids=body.course_ids,
                save=True,
            )
        except rag.RAGError as e:
            raise HTTPException(status_code=503, detail=str(e))
        sess = hist.get_session(out["session_id"])
        return {
            "session": sess,
            "session_id": out["session_id"],
            "message_id": out["message_id"],
            "text": out["text"],
            "result": out["result"],
        }

    # ------------------------------------------------------------ source viewer

    @app.get("/local/source")
    def get_source(
        chunk_id: str = Query(default=""),
        course_id: str | None = Query(default=None),
        doc_id: str | None = Query(default=None),
    ):
        idx = app.state.index
        if idx is None:
            raise HTTPException(status_code=404, detail="Индекс не загружен.")
        chunk = None
        if chunk_id:
            chunk = (
                idx.get_chunk(chunk_id, course_id=course_id)
                if isinstance(idx, rag.MultiIndex)
                else idx.get_chunk(chunk_id)
            )
        target_doc_id = doc_id or (chunk.get("doc_id") if chunk else "")
        target_course_id = course_id or (chunk.get("course_id") if chunk else None)
        if not target_doc_id:
            raise HTTPException(status_code=404, detail="Источник не найден.")
        sections = (
            idx.get_document_sections(target_doc_id, course_id=target_course_id)
            if isinstance(idx, rag.MultiIndex)
            else idx.get_document_sections(target_doc_id)
        )
        if not sections:
            raise HTTPException(status_code=404, detail="Разделы документа не найдены.")
        first = sections[0]
        return {
            "course_id": first.get("course_id", "default"),
            "doc_id": target_doc_id,
            "doc_title": first.get("doc_title", target_doc_id),
            "source": first.get("source", ""),
            "active_chunk_id": chunk_id,
            "active_section": chunk.get("section", "") if chunk else "",
            "sections": [
                {
                    "chunk_id": s.get("id", ""),
                    "section": s.get("section", ""),
                    "section_title": s.get("section_title", ""),
                    "text": s.get("text", ""),
                }
                for s in sections
            ],
        }

    # ------------------------------------------------------------ feedback & bookmarks

    @app.post("/local/feedback")
    def submit_feedback(body: FeedbackIn):
        if body.rating not in (1, -1):
            raise HTTPException(status_code=422, detail="rating должен быть 1 или -1.")
        hist.set_feedback(body.message_id, body.rating, reason=body.reason)

        synced = False
        tok = _token()
        if tok:
            # Находим сообщение ассистента и предыдущий вопрос для отправки на сервер
            with hist._lock:
                row = hist._conn.execute(
                    """SELECT m.id, m.session_id, m.content, m.status, m.sources, m.meta,
                              s.course_ids,
                              (SELECT q.content FROM messages q
                               WHERE q.session_id = m.session_id AND q.role = 'user' AND q.id < m.id
                               ORDER BY q.id DESC LIMIT 1) AS question
                       FROM messages m
                       JOIN sessions s ON s.id = m.session_id
                       WHERE m.id = ? AND m.role = 'assistant'""",
                    (body.message_id,),
                ).fetchone()
            if row:
                meta = json.loads(row["meta"]) if row["meta"] else {}
                sources = json.loads(row["sources"]) if row["sources"] else []
                cids = json.loads(row["course_ids"]) if row["course_ids"] else []
                try:
                    app.state.request_fn(
                        "POST", _server_url(), "/api/feedback", token=tok,
                        json={
                            "course_ids": cids,
                            "question": row["question"] or "",
                            "answer": row["content"] or "",
                            "status": row["status"] or "",
                            "sources": sources,
                            "rating": body.rating,
                            "reason": body.reason,
                            "model": meta.get("model", ""),
                        },
                    )
                    synced = True
                except SyncError:
                    synced = False
        return {"ok": True, "synced_to_server": synced}

    @app.get("/local/bookmarks")
    def list_bookmarks():
        return hist.list_bookmarks(limit=100)

    @app.post("/local/bookmarks")
    def add_bookmark(body: BookmarkIn):
        bid = hist.add_bookmark(body.message_id, note=body.note)
        return {"ok": True, "bookmark_id": bid}

    @app.delete("/local/bookmarks/{message_id}")
    def remove_bookmark(message_id: int):
        hist.remove_bookmark(message_id)
        return {"ok": True}

    # ------------------------------------------------------------ search

    @app.get("/local/search")
    def search(
        q: str = Query(min_length=1),
        scope: str = Query(default="all"),
        course_ids: str | None = Query(default=None),
        hybrid: bool = Query(default=False),
        k: int = Query(default=12, ge=1, le=50),
    ):
        if scope not in ("all", "chats", "docs"):
            raise HTTPException(status_code=422, detail="scope должен быть all, chats или docs.")
        cids = [c.strip() for c in course_ids.split(",") if c.strip()] if course_ids else None
        chats = hist.search_messages(q, limit=k) if scope in ("all", "chats") else []
        docs: list[dict[str, Any]] = []
        if scope in ("all", "docs") and app.state.index is not None:
            if hybrid:
                _check_embed_model_compat(app.state.index, cids)
            mentor = Mentor(index=app.state.index, history=hist)
            try:
                docs = mentor.search(q, scope="docs", course_ids=cids, k=k, hybrid=hybrid)["docs"]
            except rag.RAGError as e:
                raise HTTPException(status_code=503, detail=str(e))
        return {"query": q, "scope": scope, "chats": chats, "docs": docs}

    # ------------------------------------------------------------ quiz proxy

    @app.get("/local/quiz/{course_id}/topics")
    def quiz_topics(course_id: str):
        tok = _require_auth()
        try:
            return app.state.request_fn(
                "GET", _server_url(), f"/api/courses/{course_id}/quiz/topics", token=tok
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/quiz/{course_id}/questions")
    def quiz_questions(course_id: str, topic: str | None = None, include_drafts: bool = True):
        tok = _require_auth()
        params: dict[str, Any] = {"include_drafts": str(include_drafts).lower()}
        if topic is not None:
            params["topic"] = topic
        try:
            return app.state.request_fn(
                "GET", _server_url(), f"/api/courses/{course_id}/quiz/questions",
                token=tok, params=params,
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.post("/local/quiz/questions/{question_id}/answer")
    def quiz_answer(question_id: int, body: QuizAnswerIn):
        tok = _require_auth()
        try:
            return app.state.request_fn(
                "POST", _server_url(), f"/api/quiz/questions/{question_id}/answer",
                token=tok, json={"selected_index": body.selected_index},
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/quiz/my-attempts")
    def quiz_my_attempts(course_id: str | None = None):
        tok = _require_auth()
        params = {"course_id": course_id} if course_id else None
        try:
            return app.state.request_fn(
                "GET", _server_url(), "/api/quiz/my-attempts", token=tok, params=params
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    # ------------------------------------------------------------ teacher proxy

    @app.post("/local/teacher/courses")
    async def teacher_create_course(request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn("POST", _server_url(), "/api/courses", token=tok, json=payload).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.patch("/local/teacher/courses/{course_id}")
    async def teacher_update_course(course_id: str, request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn(
                "PATCH", _server_url(), f"/api/courses/{course_id}", token=tok, json=payload
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.delete("/local/teacher/courses/{course_id}")
    def teacher_delete_course(course_id: str):
        tok = _require_teacher()
        try:
            app.state.request_fn("DELETE", _server_url(), f"/api/courses/{course_id}", token=tok)
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"ok": True}

    @app.post("/local/teacher/courses/{course_id}/files")
    async def teacher_upload_file(
        course_id: str,
        file: UploadFile = File(...),
        doc_id: str = Form(""),
        rel_path: str = Form(""),
    ):
        tok = _require_teacher()
        data = await file.read()
        try:
            r = app.state.request_fn(
                "POST", _server_url(), f"/api/courses/{course_id}/files", token=tok,
                timeout=120,
                data={"doc_id": doc_id, "rel_path": rel_path},
                files={"file": (file.filename or "file", data, file.content_type or "application/octet-stream")},
            )
            return r.json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.delete("/local/teacher/courses/{course_id}/files/{file_id}")
    def teacher_delete_file(course_id: str, file_id: int):
        tok = _require_teacher()
        try:
            app.state.request_fn(
                "DELETE", _server_url(), f"/api/courses/{course_id}/files/{file_id}", token=tok
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"ok": True}

    @app.post("/local/teacher/courses/{course_id}/build-index")
    def teacher_build_index(course_id: str):
        tok = _require_teacher()
        try:
            res = build_and_upload_course_bundle(
                course_id, _server_url(), tok, courses_dir=cdir, request_fn=app.state.request_fn
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        except rag.RAGError as e:
            raise HTTPException(status_code=503, detail=str(e))
        _reload_index()
        return res

    @app.post("/local/teacher/courses/{course_id}/quiz/generate")
    def teacher_generate_quiz(course_id: str, body: QuizGenerateIn):
        tok = _require_teacher()
        idx = app.state.index
        if idx is None:
            _reload_index()
            idx = app.state.index
        if idx is None:
            raise HTTPException(status_code=400, detail="Сначала соберите или синхронизируйте индекс курса.")
        course_idx = idx.indexes.get(course_id) if isinstance(idx, rag.MultiIndex) else idx
        if course_idx is None:
            raise HTTPException(status_code=400, detail="Локальный индекс для этого курса не найден.")
        try:
            drafts = generate_quiz_drafts(course_idx.chunks, max_questions=body.max_questions)
        except rag.RAGError as e:
            raise HTTPException(status_code=503, detail=str(e))
        if not drafts:
            return {"generated": 0, "questions": []}
        try:
            created = app.state.request_fn(
                "POST", _server_url(), f"/api/courses/{course_id}/quiz/questions/bulk",
                token=tok, json={"questions": drafts},
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"generated": len(created), "questions": created}

    @app.post("/local/teacher/courses/{course_id}/quiz/questions")
    async def teacher_create_question(course_id: str, request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn(
                "POST", _server_url(), f"/api/courses/{course_id}/quiz/questions",
                token=tok, json=payload,
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.patch("/local/teacher/quiz/questions/{question_id}")
    async def teacher_patch_question(question_id: int, request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn(
                "PATCH", _server_url(), f"/api/quiz/questions/{question_id}",
                token=tok, json=payload,
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.delete("/local/teacher/quiz/questions/{question_id}")
    def teacher_delete_question(question_id: int):
        tok = _require_teacher()
        try:
            app.state.request_fn(
                "DELETE", _server_url(), f"/api/quiz/questions/{question_id}", token=tok
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"ok": True}

    @app.get("/local/teacher/feedback")
    def teacher_list_feedback(rating: int | None = None, course_id: str | None = None):
        tok = _require_teacher()
        params: dict[str, Any] = {}
        if rating in (1, -1):
            params["rating"] = rating
        if course_id:
            params["course_id"] = course_id
        try:
            return app.state.request_fn(
                "GET", _server_url(), "/api/feedback", token=tok, params=params
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/teacher/feedback/stats")
    def teacher_feedback_stats():
        tok = _require_teacher()
        try:
            return app.state.request_fn(
                "GET", _server_url(), "/api/feedback/stats", token=tok
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/teacher/courses/{course_id}/members")
    def teacher_course_members(course_id: str):
        tok = _require_teacher()
        try:
            return app.state.request_fn(
                "GET", _server_url(), f"/api/courses/{course_id}/members", token=tok
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.post("/local/teacher/courses/{course_id}/members")
    async def teacher_add_course_members(course_id: str, request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn(
                "POST", _server_url(), f"/api/courses/{course_id}/members",
                token=tok, json=payload,
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.delete("/local/teacher/courses/{course_id}/members/{user_id}")
    def teacher_remove_course_member(course_id: str, user_id: int):
        tok = _require_teacher()
        try:
            app.state.request_fn(
                "DELETE", _server_url(), f"/api/courses/{course_id}/members/{user_id}", token=tok
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"ok": True}

    @app.post("/local/teacher/courses/{course_id}/groups")
    async def teacher_add_course_group(course_id: str, request: Request):
        tok = _require_teacher()
        payload = await request.json()
        try:
            return app.state.request_fn(
                "POST", _server_url(), f"/api/courses/{course_id}/groups",
                token=tok, json=payload,
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.delete("/local/teacher/courses/{course_id}/groups/{group}")
    def teacher_remove_course_group(course_id: str, group: str):
        tok = _require_teacher()
        encoded = requests.utils.quote(group, safe="")
        try:
            app.state.request_fn(
                "DELETE", _server_url(), f"/api/courses/{course_id}/groups/{encoded}", token=tok
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        return {"ok": True}

    @app.get("/local/teacher/students")
    def teacher_search_students(q: str = "", group: str = ""):
        tok = _require_teacher()
        params: dict[str, Any] = {"role": "student"}
        if q.strip():
            params["q"] = q.strip()
        if group.strip():
            params["group"] = group.strip()
        try:
            return app.state.request_fn(
                "GET", _server_url(), "/api/auth/users", token=tok, params=params
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/teacher/groups")
    def teacher_list_groups():
        tok = _require_teacher()
        try:
            return app.state.request_fn(
                "GET", _server_url(), "/api/auth/groups", token=tok
            ).json()
        except SyncError as e:
            raise _handle_sync_error(e)

    @app.get("/local/teacher/feedback/export.csv")
    def teacher_feedback_export():
        tok = _require_teacher()
        try:
            r = app.state.request_fn(
                "GET", _server_url(), "/api/feedback/export.csv", token=tok
            )
        except SyncError as e:
            raise _handle_sync_error(e)
        return StreamingResponse(
            iter([r.content]),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="feedback_export.csv"'},
        )

    # ------------------------------------------------------------ SPA static

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("local/"):
            raise HTTPException(status_code=404, detail="Not found")
        if not dist.exists():
            return Response(
                "Фронтенд не собран. Выполните: cd desktop/frontend && npm install && npm run build",
                status_code=503,
                media_type="text/plain; charset=utf-8",
            )
        candidate = (dist / full_path).resolve()
        if full_path and dist.resolve() in candidate.parents and candidate.is_file():
            return FileResponse(candidate)
        index_html = dist / "index.html"
        if index_html.exists():
            return FileResponse(index_html)
        raise HTTPException(status_code=404, detail="index.html не найден")

    return app
