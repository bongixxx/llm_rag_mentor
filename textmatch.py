"""Мягкое сравнение текстов для автоматической проверки ответов."""
import re

_DROP = re.compile(r"[\s,.;:«»\"'()\[\]–—\-*_`]+")


def norm(s: str) -> str:
    return _DROP.sub("", s.lower().replace("ё", "е"))


def stems(s: str, n: int = 5) -> list[str]:
    return [w[:n] for w in re.findall(r"\w+", s.lower().replace("ё", "е"))]


def coverage(text: str, phrase: str) -> float:
    """Доля основ слов фразы, найденных в тексте (1.0 при точном вхождении)."""
    if norm(phrase) and norm(phrase) in norm(text):
        return 1.0
    ps = stems(phrase)
    if not ps:
        return 0.0
    ts = set(stems(text))
    return sum(1 for p in ps if p in ts) / len(ps)


def phrase_hit(text: str, phrase: str, thr: float = 0.75) -> bool:
    return coverage(text, phrase) >= thr
