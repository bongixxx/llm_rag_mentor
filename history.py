"""Локальная история диалогов на SQLite (сессии, курсы, отзывы, избранное, FTS5-поиск)."""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path

import config as C

SCHEMA_VERSION = 2

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT,
    course_ids TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT,
    sources TEXT,
    meta TEXT,
    feedback INTEGER CHECK (feedback IN (-1, 1) OR feedback IS NULL),
    feedback_reason TEXT
);

CREATE TABLE IF NOT EXISTS bookmarks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER UNIQUE NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    note TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
"""

FTS_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts USING fts5(
    content,
    content='messages',
    content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS messages_ai AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER IF NOT EXISTS messages_ad AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
END;

CREATE TRIGGER IF NOT EXISTS messages_au AFTER UPDATE OF content ON messages BEGIN
    INSERT INTO messages_fts(messages_fts, rowid, content) VALUES ('delete', old.id, old.content);
    INSERT INTO messages_fts(rowid, content) VALUES (new.id, new.content);
END;
"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _parse_courses(raw: str | None) -> list[str]:
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return [str(x) for x in data] if isinstance(data, list) else []
    except (json.JSONDecodeError, TypeError):
        return []


def _encode_courses(course_ids: list[str] | None) -> str | None:
    if not course_ids:
        return None
    cleaned = [str(c).strip() for c in course_ids if str(c).strip()]
    return json.dumps(cleaned, ensure_ascii=False) if cleaned else None


def _fts_query(raw: str) -> str:
    """Превращает произвольный запрос в безопасное FTS5-выражение с префиксным поиском."""
    tokens = re.findall(r"\w+", raw, flags=re.UNICODE)
    return " ".join(f'"{t}"*' for t in tokens if t)


class ChatHistory:
    """Хранилище сессий, сообщений, оценок ответов, избранного и полнотекстового поиска."""

    def __init__(self, path: Path | str = C.HISTORY_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA recursive_triggers = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA_SQL)
            ver = self._conn.execute("PRAGMA user_version").fetchone()[0]
            if ver < 2:
                self._migrate_to_v2()
            else:
                self._conn.executescript(FTS_SQL)
            self._conn.commit()

    def _table_columns(self, table: str) -> set[str]:
        rows = self._conn.execute(f"PRAGMA table_info({table})").fetchall()
        return {r["name"] for r in rows}

    def _migrate_to_v2(self) -> None:
        if "course_ids" not in self._table_columns("sessions"):
            self._conn.execute("ALTER TABLE sessions ADD COLUMN course_ids TEXT")
        if "feedback_reason" not in self._table_columns("messages"):
            self._conn.execute("ALTER TABLE messages ADD COLUMN feedback_reason TEXT")
        self._conn.executescript(FTS_SQL)
        self._conn.execute("INSERT INTO messages_fts(messages_fts) VALUES('rebuild')")
        self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "ChatHistory":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def new_session(self, title: str | None = None,
                    course_ids: list[str] | None = None) -> str:
        sid = uuid.uuid4().hex
        now = _now()
        with self._lock:
            self._conn.execute(
                """INSERT INTO sessions (id, title, course_ids, created_at, updated_at, archived)
                   VALUES (?, ?, ?, ?, ?, 0)""",
                (sid, title.strip() if title else None, _encode_courses(course_ids), now, now),
            )
            self._conn.commit()
        return sid

    def get_session(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                """SELECT s.id, s.title, s.course_ids, s.created_at, s.updated_at, s.archived,
                          COUNT(m.id) AS message_count
                   FROM sessions s
                   LEFT JOIN messages m ON m.session_id = s.id
                   WHERE s.id = ?
                   GROUP BY s.id""",
                (session_id,),
            ).fetchone()
        if not row:
            return None
        d = dict(row)
        d["course_ids"] = _parse_courses(d["course_ids"])
        return d

    def set_session_courses(self, session_id: str, course_ids: list[str] | None) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET course_ids = ?, updated_at = ? WHERE id = ?",
                (_encode_courses(course_ids), _now(), session_id),
            )
            self._conn.commit()

    def list_sessions(self, limit: int = 50, include_archived: bool = False) -> list[dict]:
        where = "" if include_archived else "WHERE s.archived = 0"
        sql = f"""
            SELECT s.id, s.title, s.course_ids, s.created_at, s.updated_at, s.archived,
                   COUNT(m.id) AS message_count
            FROM sessions s
            LEFT JOIN messages m ON m.session_id = s.id
            {where}
            GROUP BY s.id
            ORDER BY s.updated_at DESC, s.rowid DESC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["course_ids"] = _parse_courses(d["course_ids"])
            out.append(d)
        return out

    def last_session_id(self) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM sessions WHERE archived = 0 ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return row["id"] if row else None

    def get_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT m.id, m.session_id, m.role, m.content, m.created_at, m.status,
                          m.sources, m.meta, m.feedback, m.feedback_reason,
                          CASE WHEN b.id IS NOT NULL THEN 1 ELSE 0 END AS bookmarked
                   FROM messages m
                   LEFT JOIN bookmarks b ON b.message_id = m.id
                   WHERE m.session_id = ?
                   ORDER BY m.id ASC""",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            d["meta"] = json.loads(d["meta"]) if d["meta"] else {}
            d["bookmarked"] = bool(d["bookmarked"])
            out.append(d)
        return out

    def add_message(self, session_id: str, role: str, content: str,
                    status: str | None = None, sources: list[str] | None = None,
                    meta: dict | None = None) -> int:
        now = _now()
        src_json = json.dumps(sources, ensure_ascii=False) if sources is not None else None
        meta_json = json.dumps(meta, ensure_ascii=False) if meta is not None else None
        with self._lock:
            cur = self._conn.execute(
                """INSERT INTO messages (session_id, role, content, created_at, status, sources, meta)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (session_id, role, content, now, status, src_json, meta_json),
            )
            self._conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def add_exchange(self, session_id: str, question: str, answer_text: str,
                     res: dict) -> tuple[int, int]:
        now = _now()
        meta = {
            "retrieved": res.get("retrieved", []),
            "sources_detail": res.get("sources_detail", []),
            "evidence": res.get("evidence", []),
            "flags": res.get("flags", []),
            "top_score": res.get("top_score"),
            "gated": res.get("gated", False),
            "latency": res.get("latency"),
            "evidence_ok": res.get("evidence_ok"),
            "evidence_total": res.get("evidence_total"),
            "model": res.get("model", ""),
            "kb_hash": res.get("kb_hash", ""),
        }
        sources = res.get("sources_pretty", [])
        with self._lock:
            u_cur = self._conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, 'user', ?, ?)",
                (session_id, question, now),
            )
            a_cur = self._conn.execute(
                """INSERT INTO messages (session_id, role, content, created_at, status, sources, meta)
                   VALUES (?, 'assistant', ?, ?, ?, ?, ?)""",
                (session_id, answer_text, now, res.get("status"),
                 json.dumps(sources, ensure_ascii=False),
                 json.dumps(meta, ensure_ascii=False)),
            )
            row = self._conn.execute("SELECT title FROM sessions WHERE id = ?", (session_id,)).fetchone()
            title = (row["title"] if row else None) or question.strip().replace("\n", " ")[:60]
            self._conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title, now, session_id),
            )
            self._conn.commit()
            return int(u_cur.lastrowid), int(a_cur.lastrowid)

    def recent_user_questions(self, session_id: str, n: int) -> list[str]:
        if n <= 0:
            return []
        with self._lock:
            rows = self._conn.execute(
                "SELECT content FROM messages WHERE session_id = ? AND role = 'user' ORDER BY id DESC LIMIT ?",
                (session_id, n),
            ).fetchall()
        return [r["content"] for r in reversed(rows)]

    def rename_session(self, session_id: str, title: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET title = ?, updated_at = ? WHERE id = ?",
                (title.strip(), _now(), session_id),
            )
            self._conn.commit()

    def archive_session(self, session_id: str, archived: bool = True) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET archived = ?, updated_at = ? WHERE id = ?",
                (1 if archived else 0, _now(), session_id),
            )
            self._conn.commit()

    def delete_session(self, session_id: str) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.commit()

    # ------------------------------------------------------------ оценки (KPI)

    def set_feedback(self, message_id: int, value: int | None,
                     reason: str | None = None) -> None:
        if value not in (1, -1, None):
            raise ValueError("feedback должен быть 1, -1 или None")
        clean_reason = reason.strip() if isinstance(reason, str) and reason.strip() else None
        if value is None and reason is None:
            clean_reason = None
        with self._lock:
            self._conn.execute(
                """UPDATE messages SET feedback = ?, feedback_reason = ?
                   WHERE id = ? AND role = 'assistant'""",
                (value, clean_reason, message_id),
            )
            self._conn.commit()

    def list_feedback(self, value: int | None = None, limit: int = 100) -> list[dict]:
        params: list = []
        cond = "m.role = 'assistant' AND m.feedback IS NOT NULL"
        if value is not None:
            cond += " AND m.feedback = ?"
            params.append(value)
        params.append(limit)
        sql = f"""
            SELECT m.id, m.session_id, s.title AS session_title, m.content, m.status,
                   m.sources, m.feedback, m.feedback_reason, m.created_at,
                   (SELECT q.content FROM messages q
                    WHERE q.session_id = m.session_id AND q.role = 'user' AND q.id < m.id
                    ORDER BY q.id DESC LIMIT 1) AS question
            FROM messages m
            JOIN sessions s ON s.id = m.session_id
            WHERE {cond}
            ORDER BY m.id DESC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            out.append(d)
        return out

    def feedback_stats(self) -> dict:
        with self._lock:
            row = self._conn.execute(
                """SELECT
                       COUNT(*) AS total_answers,
                       SUM(CASE WHEN feedback = 1 THEN 1 ELSE 0 END) AS positive,
                       SUM(CASE WHEN feedback = -1 THEN 1 ELSE 0 END) AS negative
                   FROM messages WHERE role = 'assistant'"""
            ).fetchone()
            reason_rows = self._conn.execute(
                """SELECT feedback_reason, COUNT(*) AS cnt
                   FROM messages
                   WHERE role = 'assistant' AND feedback = -1
                         AND feedback_reason IS NOT NULL AND feedback_reason != ''
                   GROUP BY feedback_reason
                   ORDER BY cnt DESC"""
            ).fetchall()
        total = int(row["total_answers"] or 0)
        pos = int(row["positive"] or 0)
        neg = int(row["negative"] or 0)
        rated = pos + neg
        return {
            "total_answers": total,
            "rated": rated,
            "positive": pos,
            "negative": neg,
            "accuracy": (pos / rated) if rated else None,
            "by_reason": {r["feedback_reason"]: int(r["cnt"]) for r in reason_rows},
        }

    # ------------------------------------------------------------ избранное

    def add_bookmark(self, message_id: int, note: str | None = None) -> int:
        clean_note = note.strip() if isinstance(note, str) and note.strip() else None
        now = _now()
        with self._lock:
            self._conn.execute(
                """INSERT INTO bookmarks (message_id, note, created_at) VALUES (?, ?, ?)
                   ON CONFLICT(message_id) DO UPDATE SET note = excluded.note""",
                (message_id, clean_note, now),
            )
            row = self._conn.execute(
                "SELECT id FROM bookmarks WHERE message_id = ?", (message_id,)
            ).fetchone()
            self._conn.commit()
            return int(row["id"])

    def remove_bookmark(self, message_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM bookmarks WHERE message_id = ?", (message_id,))
            self._conn.commit()

    def is_bookmarked(self, message_id: int) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM bookmarks WHERE message_id = ?", (message_id,)
            ).fetchone()
        return row is not None

    def list_bookmarks(self, limit: int = 100) -> list[dict]:
        sql = """
            SELECT b.id AS bookmark_id, b.message_id, b.note, b.created_at AS bookmarked_at,
                   m.session_id, s.title AS session_title, m.role, m.content,
                   m.status, m.sources, m.created_at,
                   (SELECT q.content FROM messages q
                    WHERE q.session_id = m.session_id AND q.role = 'user' AND q.id < m.id
                    ORDER BY q.id DESC LIMIT 1) AS question
            FROM bookmarks b
            JOIN messages m ON m.id = b.message_id
            JOIN sessions s ON s.id = m.session_id
            ORDER BY b.id DESC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, (limit,)).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            out.append(d)
        return out

    # ------------------------------------------------------------ FTS5 поиск

    def search_messages(self, query: str, limit: int = 20,
                        session_id: str | None = None,
                        include_archived: bool = False) -> list[dict]:
        fts_q = _fts_query(query)
        if not fts_q:
            return []
        params: list = [fts_q]
        conds = ["messages_fts MATCH ?"]
        if session_id is not None:
            conds.append("m.session_id = ?")
            params.append(session_id)
        if not include_archived:
            conds.append("s.archived = 0")
        params.append(limit)
        sql = f"""
            SELECT m.id, m.session_id, s.title AS session_title, m.role, m.content,
                   m.status, m.sources, m.created_at,
                   snippet(messages_fts, 0, '<mark>', '</mark>', '…', 24) AS snippet,
                   bm25(messages_fts) AS rank
            FROM messages_fts
            JOIN messages m ON m.id = messages_fts.rowid
            JOIN sessions s ON s.id = m.session_id
            WHERE {' AND '.join(conds)}
            ORDER BY rank ASC
            LIMIT ?
        """
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            out.append(d)
        return out

    def export_markdown(self, session_id: str) -> str:
        with self._lock:
            sess = self._conn.execute(
                "SELECT id, title, created_at, updated_at FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        if not sess:
            raise KeyError(f"Сессия не найдена: {session_id}")
        msgs = self.get_messages(session_id)
        title = sess["title"] or "(без названия)"
        lines = [f"# {title}", "", f"- Сессия: `{sess['id']}`", f"- Обновлена: {sess['updated_at']}", ""]
        for m in msgs:
            who = "Студент" if m["role"] == "user" else "Наставник"
            lines.append(f"## {who} ({m['created_at']})")
            lines.append("")
            lines.append(m["content"])
            if m["role"] == "assistant" and m.get("feedback") is not None:
                mark = "верно (+1)" if m["feedback"] == 1 else "неверно (-1)"
                extra = f" ({m['feedback_reason']})" if m.get("feedback_reason") else ""
                lines.append("")
                lines.append(f"_Оценка: {mark}{extra}_")
            lines.append("")
        return "\n".join(lines).strip() + "\n"
