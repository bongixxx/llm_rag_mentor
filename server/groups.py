"""Нормализация и проверка номера академической группы."""
from __future__ import annotations

import re

GROUP_ERROR_MESSAGE = "Укажите академическую группу в формате РИ-340912."
GROUP_RE = re.compile(r"^[А-ЯЁA-Z]{1,10}-\d{1,10}[А-ЯЁA-Z]?$")
_DASH_RE = re.compile(r"[–—‐]")
_SPACE_RE = re.compile(r"\s+")


def normalize_group(raw: str) -> str:
    s = _DASH_RE.sub("-", raw or "")
    s = _SPACE_RE.sub("", s)
    return s.upper()


def is_valid_group(group: str) -> bool:
    return bool(GROUP_RE.match(group))
