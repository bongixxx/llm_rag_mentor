"""Человекочитаемое форматирование ошибок валидации и ответов API."""
from __future__ import annotations

from typing import Any

FIELD_LABELS: dict[str, str] = {
    "username": "Логин",
    "password": "Пароль",
    "full_name": "Имя и фамилия",
    "academic_group": "Академическая группа",
    "invite_code": "Код приглашения",
    "teacher_code": "Код преподавателя",
    "role": "Роль",
    "title": "Название",
    "description": "Описание",
    "question": "Вопрос",
    "options": "Варианты ответа",
    "correct_index": "Верный вариант",
    "group": "Группа",
    "rating": "Оценка",
}


def format_validation_errors(errors: list[dict[str, Any]]) -> str:
    parts: list[str] = []
    for err in errors:
        if not isinstance(err, dict):
            parts.append(str(err))
            continue
        loc = err.get("loc") or ()
        raw_field = str(loc[-1]) if loc else "поле"
        field = FIELD_LABELS.get(raw_field, raw_field)
        etype = str(err.get("type") or "")
        ctx = err.get("ctx") if isinstance(err.get("ctx"), dict) else {}

        if etype == "missing":
            parts.append(f"{field}: обязательное поле")
        elif etype == "string_too_short":
            parts.append(f"{field}: минимум {ctx.get('min_length', '')} симв.")
        elif etype == "string_too_long":
            parts.append(f"{field}: максимум {ctx.get('max_length', '')} симв.")
        elif etype == "too_short":
            parts.append(f"{field}: минимум {ctx.get('min_length', '')} элементов")
        elif etype == "too_long":
            parts.append(f"{field}: максимум {ctx.get('max_length', '')} элементов")
        elif etype == "literal_error":
            parts.append(f"{field}: недопустимое значение")
        elif etype == "value_error":
            msg = str(err.get("msg") or "некорректное значение")
            if msg.startswith("Value error, "):
                msg = msg[len("Value error, "):]
            parts.append(f"{field}: {msg}")
        else:
            parts.append(f"{field}: некорректное значение")
    if not parts:
        return "Некорректные данные запроса."
    return "Некорректные данные: " + "; ".join(parts) + "."


def humanize_detail(detail: Any) -> str:
    if isinstance(detail, str):
        return detail.strip() or "Ошибка сервера."
    if isinstance(detail, list):
        return format_validation_errors(detail)
    if isinstance(detail, dict):
        msg = detail.get("message") or detail.get("msg")
        if msg:
            return str(msg)
        return "Ошибка сервера."
    return str(detail) if detail is not None else "Ошибка сервера."
