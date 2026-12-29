"""Локальная история диалогов на SQLite (без сервера и внешних зависимостей)."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime
from pathlib import Path

import config as C

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT,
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
    feedback INTEGER CHECK (feedback IN (-1, 1) OR feedback IS NULL)
);

CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
"""


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


class ChatHistory:
    """Хранилище сессий, сообщений и пользовательских оценок ответов."""

    def __init__(self, path: Path | str = C.HISTORY_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.executescript(SCHEMA_SQL)
            ver = self._conn.execute("PRAGMA user_version").fetchone()[0]
            if ver < SCHEMA_VERSION:
                self._conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "ChatHistory":
        return self

    def __exit__(self, *_) -> None:
        self.close()

    def new_session(self, title: str | None = None) -> str:
        sid = uuid.uuid4().hex
        now = _now()
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, title, created_at, updated_at, archived) VALUES (?, ?, ?, ?, 0)",
                (sid, title.strip() if title else None, now, now),
            )
            self._conn.commit()
        return sid

    def list_sessions(self, limit: int = 50, include_archived: bool = False) -> list[dict]:
        where = "" if include_archived else "WHERE s.archived = 0"
        sql = f"""
            SELECT s.id, s.title, s.created_at, s.updated_at, s.archived,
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
        return [dict(r) for r in rows]

    def last_session_id(self) -> str | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT id FROM sessions WHERE archived = 0 ORDER BY updated_at DESC, rowid DESC LIMIT 1"
            ).fetchone()
        return row["id"] if row else None

    def get_messages(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, session_id, role, content, created_at, status, sources, meta, feedback
                   FROM messages WHERE session_id = ? ORDER BY id ASC""",
                (session_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["sources"] = json.loads(d["sources"]) if d["sources"] else []
            d["meta"] = json.loads(d["meta"]) if d["meta"] else {}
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

    def set_feedback(self, message_id: int, value: int | None) -> None:
        if value not in (1, -1, None):
            raise ValueError("feedback должен быть 1, -1 или None")
        with self._lock:
            self._conn.execute(
                "UPDATE messages SET feedback = ? WHERE id = ? AND role = 'assistant'",
                (value, message_id),
            )
            self._conn.commit()

    def feedback_stats(self) -> dict:
        with self._lock:
            row = self._conn.execute(
                """SELECT
                       COUNT(*) AS total_answers,
                       SUM(CASE WHEN feedback = 1 THEN 1 ELSE 0 END) AS positive,
                       SUM(CASE WHEN feedback = -1 THEN 1 ELSE 0 END) AS negative
                   FROM messages WHERE role = 'assistant'"""
            ).fetchone()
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
        }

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
                lines.append("")
                lines.append(f"_Оценка: {mark}_")
            lines.append("")
        return "\n".join(lines).strip() + "\n"
