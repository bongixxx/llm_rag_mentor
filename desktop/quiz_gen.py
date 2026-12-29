"""Генерация черновиков вопросов самопроверки через локальную LM Studio с проверкой цитат."""
from __future__ import annotations

import json
import random
from typing import Any

import config as C
import rag
from textmatch import phrase_hit

QUIZ_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string"},
        "question": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "correct_index": {"type": "integer"},
        "explanation": {"type": "string"},
        "evidence": {"type": "string"},
    },
    "required": ["topic", "question", "options", "correct_index", "explanation", "evidence"],
}

QUIZ_SYSTEM_PROMPT = (
    "Ты составляешь один проверочный вопрос с выбором ответа СТРОГО по приведённому "
    "фрагменту учебного курса. Не используй внешние знания.\n"
    "Правила:\n"
    "- 4 коротких варианта ответа (options), ровно один правильный (correct_index от 0 до 3).\n"
    "- evidence — дословная цитата из фрагмента (1–2 предложения), прямо подтверждающая правильный ответ.\n"
    "- explanation — короткий разбор строго на основе evidence.\n"
    "- Отвечай только JSON по схеме."
)


def _generate_one(chunk: dict, model: str) -> dict | None:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": QUIZ_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"ДОКУМЕНТ: «{chunk.get('doc_title', '')}»\n"
                    f"РАЗДЕЛ: «{chunk.get('section_title', '')}»\n"
                    f"ТЕКСТ:\n{chunk.get('text', '')}"
                ),
            },
        ],
        "stream": False,
        "temperature": 0.2,
        "max_tokens": 900,
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "quiz_item", "strict": True, "schema": QUIZ_SCHEMA},
        },
    }
    resp = rag._post("/chat/completions", payload)
    try:
        return json.loads(resp["choices"][0]["message"]["content"])
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        return None


def generate_quiz_drafts(chunks: list[dict], max_questions: int = 5,
                         model: str | None = None,
                         llm_fn=None) -> list[dict[str, Any]]:
    """Генерирует до max_questions черновиков вопросов; отбрасывает неподтверждённые цитатой."""
    eligible = [c for c in chunks if len((c.get("text") or "").strip()) >= 200]
    if not eligible:
        return []
    candidates = list(eligible)
    if llm_fn is None:
        random.shuffle(candidates)
    model_id = model or C.LLM_MODEL
    caller = llm_fn or _generate_one

    drafts: list[dict[str, Any]] = []
    for chunk in candidates:
        if len(drafts) >= max_questions:
            break
        raw = caller(chunk, model_id)
        if not isinstance(raw, dict):
            continue
        question = str(raw.get("question") or "").strip()
        options = [str(o).strip() for o in (raw.get("options") or []) if str(o).strip()]
        correct_idx = raw.get("correct_index")
        evidence = str(raw.get("evidence") or "").strip()
        explanation = str(raw.get("explanation") or "").strip()
        topic = str(raw.get("topic") or chunk.get("section_title") or "").strip()

        if not question or len(options) < 2:
            continue
        if not isinstance(correct_idx, int) or isinstance(correct_idx, bool) or not (0 <= correct_idx < len(options)):
            continue
        # Строгая проверка: цитата обязана присутствовать в исходном тексте чанка
        if not evidence or not phrase_hit(chunk.get("text", ""), evidence, 0.75):
            continue

        drafts.append({
            "topic": topic or chunk.get("section_title", ""),
            "doc_id": chunk.get("doc_id", ""),
            "source_ref": rag.ref(chunk),
            "question": question,
            "options": options,
            "correct_index": correct_idx,
            "explanation": explanation,
            "evidence": evidence,
            "is_approved": False,
        })
    return drafts
