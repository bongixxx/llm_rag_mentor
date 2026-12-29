"""Фасад ИИ-наставника для CLI и будущего пользовательского интерфейса."""
from __future__ import annotations

import config as C
import rag
from history import ChatHistory


class Mentor:
    def __init__(self, index: rag.Index | None = None, history: ChatHistory | None = None):
        self.index = index if index is not None else rag.Index.load()
        self.history = history if history is not None else ChatHistory()

    def ask(self, question: str, session_id: str | None = None, save: bool = True,
            k: int | None = None, min_score: float | None = None,
            model: str | None = None) -> dict:
        sid = session_id
        prev: list[str] = []
        if sid is not None:
            prev = self.history.recent_user_questions(sid, C.HISTORY_TURNS)
        elif save:
            sid = self.history.new_session()

        res = rag.ask(question, self.index, k=k, min_score=min_score, model=model, history=prev)
        text = rag.render_for_student(res)
        message_id = None
        if save and sid is not None:
            _, message_id = self.history.add_exchange(sid, question, text, res)
        return {"session_id": sid, "message_id": message_id, "text": text, "result": res}

    def new_session(self, title: str | None = None) -> str:
        return self.history.new_session(title)

    def list_sessions(self, limit: int = 50, include_archived: bool = False) -> list[dict]:
        return self.history.list_sessions(limit=limit, include_archived=include_archived)

    def set_feedback(self, message_id: int, value: int | None) -> None:
        self.history.set_feedback(message_id, value)

    def close(self) -> None:
        self.history.close()
