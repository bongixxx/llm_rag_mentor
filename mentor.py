"""Фасад ИИ-наставника для CLI и будущего десктопного пользовательского интерфейса."""
from __future__ import annotations

import config as C
import rag
from history import ChatHistory


class Mentor:
    def __init__(self, index: rag.Index | rag.MultiIndex | None = None,
                 history: ChatHistory | None = None):
        self.index = index if index is not None else rag.MultiIndex.load_courses()
        self.history = history if history is not None else ChatHistory()

    def ask(self, question: str, session_id: str | None = None, save: bool = True,
            course_ids: list[str] | None = None, k: int | None = None,
            min_score: float | None = None, model: str | None = None) -> dict:
        sid = session_id
        prev: list[str] = []
        active_courses = course_ids
        if sid is not None:
            prev = self.history.recent_user_questions(sid, C.HISTORY_TURNS)
            if active_courses is None:
                sess = self.history.get_session(sid)
                if sess and sess["course_ids"]:
                    active_courses = sess["course_ids"]
        elif save:
            sid = self.history.new_session(course_ids=active_courses)

        res = rag.ask(question, self.index, k=k, min_score=min_score, model=model,
                      history=prev, course_ids=active_courses)
        text = rag.render_for_student(res)
        message_id = None
        if save and sid is not None:
            _, message_id = self.history.add_exchange(sid, question, text, res)
        return {"session_id": sid, "message_id": message_id, "text": text, "result": res}

    def search(self, query: str, scope: str = "all",
               course_ids: list[str] | None = None, k: int = 10,
               hybrid: bool = False) -> dict:
        if scope not in ("all", "chats", "docs"):
            raise ValueError("scope должен быть 'all', 'chats' или 'docs'")
        chats: list[dict] = []
        docs: list[dict] = []
        if scope in ("all", "chats"):
            chats = self.history.search_messages(query, limit=k)
        if scope in ("all", "docs"):
            if hybrid:
                raw_hits = (self.index.search(query, k, course_ids=course_ids)
                            if isinstance(self.index, rag.MultiIndex)
                            else self.index.search(query, k))
            else:
                raw_hits = (self.index.search_bm25(query, k, course_ids=course_ids)
                            if isinstance(self.index, rag.MultiIndex)
                            else self.index.search_bm25(query, k))
            docs = [
                {
                    "score": round(float(score), 4),
                    "course_id": c.get("course_id", "default"),
                    "doc_id": c.get("doc_id", ""),
                    "doc_title": c.get("doc_title", ""),
                    "section": c.get("section", ""),
                    "section_title": c.get("section_title", ""),
                    "ref": rag.ref(c),
                    "pretty": rag.pretty(c),
                    "source": c.get("source", ""),
                    "chunk_id": c.get("id", ""),
                    "snippet": c.get("text", "")[:260],
                }
                for score, c in raw_hits
            ]
        return {"query": query, "scope": scope, "chats": chats, "docs": docs}

    def list_courses(self) -> list[str]:
        if isinstance(self.index, rag.MultiIndex):
            return self.index.course_ids
        return [self.index.course_id]

    def new_session(self, title: str | None = None,
                    course_ids: list[str] | None = None) -> str:
        return self.history.new_session(title=title, course_ids=course_ids)

    def list_sessions(self, limit: int = 50, include_archived: bool = False) -> list[dict]:
        return self.history.list_sessions(limit=limit, include_archived=include_archived)

    def set_feedback(self, message_id: int, value: int | None,
                     reason: str | None = None) -> None:
        self.history.set_feedback(message_id, value, reason=reason)

    def add_bookmark(self, message_id: int, note: str | None = None) -> int:
        return self.history.add_bookmark(message_id, note=note)

    def remove_bookmark(self, message_id: int) -> None:
        self.history.remove_bookmark(message_id)

    def list_bookmarks(self, limit: int = 100) -> list[dict]:
        return self.history.list_bookmarks(limit=limit)

    def close(self) -> None:
        self.history.close()
