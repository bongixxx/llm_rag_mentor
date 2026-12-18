"""Ядро RAG: нарезка документов -> эмбеддинги -> поиск -> ответ строго по материалам."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time

import numpy as np
import requests

import config as C
from hybrid import BM25, fuse
from prompts import (ANSWER_SCHEMA, NOT_FOUND_TEXT, PARTIAL_PREFIX,
                     SYSTEM_PROMPT, USER_TEMPLATE)
from textmatch import phrase_hit

# -------------------------------------------------------------- LM Studio

def _post(path: str, payload: dict, timeout: int = 900) -> dict:
    try:
        r = requests.post(f"{C.LMSTUDIO_URL}{path}", json=payload, timeout=timeout)
    except requests.ConnectionError:
        sys.exit(f"Не удаётся подключиться к LM Studio ({C.LMSTUDIO_URL}). "
                 "Откройте вкладку Developer и нажмите Start Server.")
    if not r.ok:
        sys.exit(f"LM Studio вернула {r.status_code}: {r.text[:300]}\n"
                 "Проверьте id модели (python list_models.py) и что модель загружена.")
    return r.json()


def embed(texts: list[str], batch: int = 16) -> np.ndarray:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        data = _post("/embeddings", {"model": C.EMBED_MODEL, "input": texts[i:i + batch]})["data"]
        out += [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    arr = np.array(out, dtype=np.float32)
    return arr / (np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9)

# --------------------------------------------------------------- нарезка

HEADER_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.M)
NUM_RE = re.compile(r"^§?\s*(\d+(?:\.\d+)*)\s+(.*)$")


def parse_front_matter(raw: str) -> tuple[dict, str]:
    m = re.match(r"^---\n(.*?)\n---\n", raw, re.S)
    meta: dict = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip()
        raw = raw[m.end():]
    return meta, raw


def split_long(text: str, max_chars: int) -> list[str]:
    """Режет длинный раздел по абзацам; последний абзац переносится в следующую часть (перекрытие)."""
    if len(text) <= max_chars:
        return [text]
    paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    parts: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for p in paras:
        if cur and cur_len + len(p) + 2 > max_chars:
            parts.append("\n\n".join(cur))
            cur = [cur[-1]] if len(cur[-1]) < max_chars // 3 else []
            cur_len = sum(len(x) + 2 for x in cur)
        cur.append(p)
        cur_len += len(p) + 2
    if cur:
        parts.append("\n\n".join(cur))
    if len(parts) > 1 and len(parts[-1]) < 300:   # крошечный «хвост» приклеиваем к предыдущей части
        tail = parts.pop()
        parts[-1] += "\n\n" + tail
    return parts


def chunk_document(path) -> list[dict]:
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    meta, body = parse_front_matter(raw)
    doc_id = meta.get("doc_id", path.stem)
    base = {"doc_id": doc_id, "doc_title": meta.get("title", path.stem),
            "course": meta.get("course", ""), "file": path.name}
    heads = list(HEADER_RE.finditer(body))
    chunks: list[dict] = []
    parent = ""

    def add(section: str, title: str, text: str):
        for part, piece in enumerate(split_long(text, C.CHUNK_MAX_CHARS)):
            chunks.append({**base, "id": f"{doc_id}:{section}:{part}", "section": section,
                           "section_title": title, "parent": parent, "part": part, "text": piece})

    if not heads:
        add("intro", base["doc_title"], body.strip())
        return chunks
    pre = body[:heads[0].start()].strip()
    if pre:
        add("intro", base["doc_title"], pre)
    for i, m in enumerate(heads):
        level, title_raw = len(m.group(1)), m.group(2).strip()
        end = heads[i + 1].start() if i + 1 < len(heads) else len(body)
        text = body[m.end():end].strip()
        nm = NUM_RE.match(title_raw)
        number, title = (nm.group(1), nm.group(2).strip()) if nm else (None, title_raw)
        if level == 2:
            parent = title_raw
        if not text:
            continue
        add(number or ("intro" if not chunks else f"s{i}"), title, text)
    return chunks


def embed_text(c: dict) -> str:
    return f"{c['doc_title']} | {c['parent']} | {c['section_title']}\n{c['text']}"


def ref(c: dict) -> str:
    """Короткая ссылка, которую модель копирует в sources."""
    if c["section"][0].isdigit():
        return f"{c['doc_id']} §{c['section']}"
    return f"{c['doc_id']} ({c['section_title']})"


def pretty(c: dict) -> str:
    if c["section"][0].isdigit():
        return f"{c['doc_id']}, §{c['section']} «{c['section_title']}»"
    return f"{c['doc_id']}, «{c['section_title']}»"


def kb_hash() -> str:
    h = hashlib.sha256()
    for f in sorted(C.KB_DIR.glob("*.md")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]

# ---------------------------------------------------------------- индекс

def build_index() -> dict:
    files = sorted(C.KB_DIR.glob("*.md"))
    if not files:
        sys.exit(f"В {C.KB_DIR} нет .md-файлов.")
    chunks: list[dict] = []
    for f in files:
        chunks += chunk_document(f)
    emb = embed([embed_text(c) for c in chunks])
    C.INDEX_DIR.mkdir(exist_ok=True)
    np.save(C.INDEX_DIR / "embeddings.npy", emb)
    (C.INDEX_DIR / "chunks.json").write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"kb_hash": kb_hash(), "embed_model": C.EMBED_MODEL, "chunk_max_chars": C.CHUNK_MAX_CHARS,
            "files": [f.name for f in files], "chunks": len(chunks)}
    (C.INDEX_DIR / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


class Index:
    def __init__(self, chunks, emb, meta):
        self.chunks, self.emb, self.meta = chunks, emb, meta
        self.bm25 = BM25(chunks)

    @classmethod
    def load(cls) -> "Index":
        p = C.INDEX_DIR
        if not (p / "chunks.json").exists():
            sys.exit("Индекс не найден. Сначала выполните: python build_index.py")
        meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
        if meta.get("kb_hash") != kb_hash():
            print("⚠ Файлы в kb/ изменились после построения индекса — выполните python build_index.py",
                  file=sys.stderr)
        if meta.get("embed_model") != C.EMBED_MODEL:
            print(f"⚠ Индекс построен моделью {meta.get('embed_model')}, а сейчас EMBED_MODEL={C.EMBED_MODEL}. "
                  "Перестройте индекс.", file=sys.stderr)
        return cls(json.loads((p / "chunks.json").read_text(encoding="utf-8")),
                   np.load(p / "embeddings.npy"), meta)

    def search(self, query: str, k: int):
        q = embed([query])[0]
        dense = self.emb @ q
        order = fuse(dense, self.bm25.scores(query), k) if C.HYBRID else np.argsort(-dense)[:k]
        return [(float(dense[i]), self.chunks[i]) for i in order]

# ----------------------------------------------------------------- ответ

def build_context(hits) -> str:
    return "\n\n".join(
        f"[Фрагмент {n}]\nИСТОЧНИК: {ref(c)}\nРаздел: «{c['section_title']}»\n{c['text']}"
        for n, (_, c) in enumerate(hits, 1))


def _call_llm(messages, model: str) -> dict | None:
    for attempt in range(2):  # одна повторная попытка при битом JSON
        resp = _post("/chat/completions", {
            "model": model, "messages": messages, "stream": False,
            "temperature": 0, "seed": 42, "max_tokens": 1500 if attempt == 0 else 3000,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "mentor_answer", "strict": True,
                                                "schema": ANSWER_SCHEMA}}})
        try:
            return json.loads(resp["choices"][0]["message"]["content"])
        except (json.JSONDecodeError, KeyError, IndexError, TypeError):
            continue
    return None


def ask(question: str, index: Index, k: int | None = None, min_score: float | None = None,
        model: str | None = None) -> dict:
    k = k or C.TOP_K
    min_score = C.MIN_SCORE if min_score is None else min_score
    model = model or C.LLM_MODEL
    t0 = time.time()
    hits = index.search(question, k)
    res = {"question": question,
           "retrieved": [{"ref": ref(c), "section": c["section"], "score": round(s, 4)} for s, c in hits],
           "top_score": round(max(s for s, _ in hits), 4) if hits else 0.0,
           "gated": False, "status": "error", "answer": "", "evidence": [], "evidence_total": 0,
           "evidence_ok": 0, "sources": [], "sources_pretty": [], "sources_invalid": [], "flags": []}
    if not hits or res["top_score"] < min_score:
      # ворота до LLM: ничего похожего в базе
        res.update(status="not_found", gated=True, latency=round(time.time() - t0, 2))
        return res

    course = C.COURSE_NAME or hits[0][1]["course"] or "учебный курс"
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.replace("{course}", course)},
        {"role": "user", "content": USER_TEMPLATE.format(context=build_context(hits), question=question)}]
    out = _call_llm(messages, model)
    res["latency"] = round(time.time() - t0, 2)
    if out is None or out.get("status") not in ("found", "partial", "not_found"):
        res["flags"].append("BAD_JSON")
        return res

    res["status"] = out["status"]
    if res["status"] == "not_found":
        return res
    res["answer"] = str(out.get("answer", "")).strip()

    # --- проверка ссылок: принимаем только разделы, которые реально были в контексте
    by_section, by_ref = {}, {}
    for _, c in hits:
        by_section.setdefault(c["section"], c)
        by_ref.setdefault(ref(c), c)
    cited: list[str] = []
    raw_sources = out.get("sources", [])
    for src in raw_sources if isinstance(raw_sources, list) else []:
        src = str(src)
        found = [c["section"] for r_, c in by_ref.items() if r_ in src]
        if not found:
            nums = re.findall(r"§\s*(\d+(?:\.\d+)*)", src) or re.findall(r"\d+(?:\.\d+)+", src)
            found = [n for n in nums if n in by_section]
        if not found:
            res["sources_invalid"].append(src)
        for s in found:
            if s not in cited:
                cited.append(s)
    res["sources"] = cited
    res["sources_pretty"] = [pretty(by_section[s]) for s in cited]

    # --- проверка цитат: есть ли они в контексте
    ev = [e for e in out.get("evidence", []) if isinstance(e, str) and e.strip()]
    texts = [c["text"] for _, c in hits]
    res["evidence"] = ev
    res["evidence_total"] = len(ev)
    res["evidence_ok"] = sum(1 for e in ev if any(phrase_hit(t, e, 0.8) for t in texts))

    if not cited:
        res["flags"].append("NO_SOURCE")
    if not ev:
        res["flags"].append("NO_EVIDENCE")
    elif res["evidence_ok"] == 0:
        res["flags"].append("UNGROUNDED")
    if not res["answer"]:
        res["flags"].append("EMPTY_ANSWER")
    return res


def render_for_student(res: dict) -> str:
    st = res["status"]
    if st == "not_found":
        return NOT_FOUND_TEXT
    if st == "error" or not res["answer"]:
        return "Не удалось получить ответ. Попробуйте задать вопрос ещё раз."
    parts = []
    if st == "partial":
        parts.append(PARTIAL_PREFIX)
    parts.append(res["answer"])
    parts.append("Источник: " + "; ".join(res["sources_pretty"]) if res["sources_pretty"]
                 else "⚠ Источник определить не удалось — сверьте ответ с материалами.")
    return "\n\n".join(parts)
