"""Ядро RAG: нарезка документов -> эмбеддинги -> поиск -> ответ строго по материалам."""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import requests

import config as C
from hybrid import BM25, fuse
from prompts import (ANSWER_SCHEMA, NOT_FOUND_TEXT, PARTIAL_PREFIX,
                     SYSTEM_PROMPT, USER_TEMPLATE)
from textmatch import phrase_hit

# -------------------------------------------------------------- LM Studio

class RAGError(Exception):
    """Ошибка работы RAG-ядра (сеть/LM Studio/отсутствующий индекс или материалы)."""


def _post(path: str, payload: dict, timeout: int = 900) -> dict:
    try:
        r = requests.post(f"{C.LMSTUDIO_URL}{path}", json=payload, timeout=timeout)
    except requests.ConnectionError as e:
        raise RAGError(f"Не удаётся подключиться к LM Studio ({C.LMSTUDIO_URL}). "
                       "Откройте вкладку Developer и нажмите Start Server.") from e
    except requests.RequestException as e:
        raise RAGError(f"Ошибка запроса к LM Studio ({C.LMSTUDIO_URL}): {e}") from e
    if not r.ok:
        err_msg = ""
        try:
            body = r.json()
            if isinstance(body, dict):
                err_obj = body.get("error")
                if isinstance(err_obj, dict) and err_obj.get("message"):
                    err_msg = str(err_obj["message"])
                elif isinstance(err_obj, str):
                    err_msg = err_obj
                elif body.get("detail"):
                    err_msg = str(body["detail"])
        except ValueError:
            err_msg = r.text.strip()[:200]
        if not err_msg:
            err_msg = f"код {r.status_code}"
        raise RAGError(
            f"LM Studio вернула ошибку {r.status_code}: {err_msg}. "
            "Проверьте, что модель загружена и её id указан в Настройках."
        )
    try:
        return r.json()
    except ValueError as e:
        raise RAGError("LM Studio вернула некорректный ответ вместо JSON.") from e


def embed(texts: list[str], batch: int = 16) -> np.ndarray:
    out: list[list[float]] = []
    for i in range(0, len(texts), batch):
        resp = _post("/embeddings", {"model": C.EMBED_MODEL, "input": texts[i:i + batch]})
        if not isinstance(resp, dict) or "data" not in resp:
            raise RAGError(f"LM Studio не вернула поле 'data' для эмбеддингов (модель {C.EMBED_MODEL}).")
        data = resp["data"]
        out += [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    arr = np.array(out, dtype=np.float32)
    return arr / (np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9)

# --------------------------------------------------------------- нарезка

HEADER_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.M)
NUM_RE = re.compile(r"^§?\s*(\d+(?:\.\d+)*)\.?\s+(.*)$")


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


def _split_oversized_para(p: str, max_chars: int) -> list[str]:
    """Дробит абзац длиннее max_chars: md-таблицу — по строкам с повтором заголовка, остальное — по \\n."""
    lines = p.splitlines()
    if len(lines) >= 3 and all(ln.lstrip().startswith("|") for ln in lines):
        header = lines[:2]
        header_len = sum(len(x) + 1 for x in header)
        groups: list[str] = []
        cur = list(header)
        cur_len = header_len
        for row in lines[2:]:
            if len(cur) > 2 and cur_len + len(row) + 1 > max_chars:
                groups.append("\n".join(cur))
                cur = list(header)
                cur_len = header_len
            cur.append(row)
            cur_len += len(row) + 1
        if len(cur) > 2:
            groups.append("\n".join(cur))
        return groups or [p]

    if len(lines) > 1:
        groups = []
        cur_l: list[str] = []
        cur_len = 0
        for ln in lines:
            if cur_l and cur_len + len(ln) + 1 > max_chars:
                groups.append("\n".join(cur_l))
                cur_l = []
                cur_len = 0
            cur_l.append(ln)
            cur_len += len(ln) + 1
        if cur_l:
            groups.append("\n".join(cur_l))
        return groups
    return [p]


def split_long(text: str, max_chars: int) -> list[str]:
    """Режет длинный раздел по абзацам; последний абзац переносится в следующую часть (перекрытие)."""
    if len(text) <= max_chars:
        return [text]
    raw_paras = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    paras: list[str] = []
    for p in raw_paras:
        if len(p) > max_chars:
            paras.extend(_split_oversized_para(p, max_chars))
        else:
            paras.append(p)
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


def chunk_document(path, course_id: str = "default") -> list[dict]:
    path = Path(path)
    raw = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    meta, body = parse_front_matter(raw)
    doc_id = meta.get("doc_id", path.stem)
    base = {"doc_id": doc_id, "doc_title": meta.get("title", path.stem),
            "course": meta.get("course", ""), "course_id": course_id,
            "source": meta.get("source", ""), "file": path.name}
    heads = list(HEADER_RE.finditer(body))
    chunks: list[dict] = []
    seen_sections: set[str] = set()
    parent = ""

    def add(section: str, title: str, text: str, idx: int = 0):
        sec = f"{section}_{idx}" if section in seen_sections else section
        seen_sections.add(sec)
        for part, piece in enumerate(split_long(text, C.CHUNK_MAX_CHARS)):
            chunks.append({**base, "id": f"{doc_id}:{sec}:{part}", "section": sec,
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
        add(number or ("intro" if not chunks else f"s{i}"), title, text, idx=i)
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
        return f"«{c['doc_title']}», §{c['section']} «{c['section_title']}»"
    return f"«{c['doc_title']}», «{c['section_title']}»"


def kb_hash(kb_dir: Path | None = None) -> str:
    kb_dir = Path(kb_dir) if kb_dir is not None else C.KB_DIR
    h = hashlib.sha256()
    for f in sorted(kb_dir.glob("*.md")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]

# ---------------------------------------------------------------- индекс

def build_index(kb_dir: Path | None = None, index_dir: Path | None = None,
                course_id: str = "default") -> dict:
    kb_dir = Path(kb_dir) if kb_dir is not None else C.KB_DIR
    index_dir = Path(index_dir) if index_dir is not None else C.INDEX_DIR
    files = sorted(kb_dir.glob("*.md"))
    if not files:
        raise RAGError(f"В {kb_dir} нет .md-файлов.")
    chunks: list[dict] = []
    for f in files:
        chunks += chunk_document(f, course_id=course_id)
    emb = embed([embed_text(c) for c in chunks])
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(index_dir / "embeddings.npy", emb)
    (index_dir / "chunks.json").write_text(json.dumps(chunks, ensure_ascii=False, indent=1), encoding="utf-8")
    meta = {"course_id": course_id, "kb_hash": kb_hash(kb_dir), "embed_model": C.EMBED_MODEL,
            "chunk_max_chars": C.CHUNK_MAX_CHARS, "files": [f.name for f in files], "chunks": len(chunks)}
    (index_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    return meta


class Index:
    def __init__(self, chunks, emb, meta, course_id: str | None = None):
        cid = course_id or meta.get("course_id") or "default"
        self.course_id = cid
        for c in chunks:
            c.setdefault("course_id", cid)
            c.setdefault("source", "")
        self.chunks, self.emb, self.meta = chunks, emb, meta
        self.bm25 = BM25(chunks)
        self._by_id = {c["id"]: c for c in chunks}

    @classmethod
    def load(cls, index_dir: Path | None = None, kb_dir: Path | None = None) -> "Index":
        p = Path(index_dir) if index_dir is not None else C.INDEX_DIR
        kb = Path(kb_dir) if kb_dir is not None else (C.KB_DIR if index_dir is None else None)
        if not (p / "chunks.json").exists():
            raise RAGError("Индекс не найден. Сначала выполните: python build_index.py")
        meta = json.loads((p / "meta.json").read_text(encoding="utf-8"))
        if kb is not None and kb.exists() and meta.get("kb_hash") != kb_hash(kb):
            print(f"⚠ Файлы в {kb} изменились после построения индекса — выполните python build_index.py",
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

    def search_bm25(self, query: str, k: int) -> list[tuple[float, dict]]:
        """Чистый лексический поиск (без обращения к LM Studio)."""
        lex = self.bm25.scores(query)
        order = np.argsort(-lex)[:k]
        return [(float(lex[i]), self.chunks[i]) for i in order if lex[i] > 0]

    def get_chunk(self, chunk_id: str) -> dict | None:
        return self._by_id.get(chunk_id)

    def get_document_sections(self, doc_id: str) -> list[dict]:
        return [c for c in self.chunks if c.get("doc_id") == doc_id]


class MultiIndex:
    """Объединение нескольких курсовых индексов с фильтрацией по course_ids."""

    def __init__(self, indexes: dict[str, Index]):
        self.indexes: dict[str, Index] = {}
        for cid, idx in indexes.items():
            for c in idx.chunks:
                c.setdefault("course_id", cid)
                c.setdefault("source", "")
            self.indexes[cid] = idx

    @property
    def course_ids(self) -> list[str]:
        return sorted(self.indexes.keys())

    @property
    def meta(self) -> dict:
        return {
            "courses": self.course_ids,
            "chunks": sum(len(idx.chunks) for idx in self.indexes.values()),
            "kb_hash": "|".join(f"{cid}:{self.indexes[cid].meta.get('kb_hash', '')}"
                                for cid in self.course_ids),
        }

    @classmethod
    def load_courses(cls, course_ids: list[str] | None = None,
                     courses_dir: Path | None = None,
                     fallback_default: bool = True) -> "MultiIndex":
        cdir = Path(courses_dir) if courses_dir is not None else C.COURSES_DIR
        indexes: dict[str, Index] = {}
        if course_ids is not None:
            for cid in course_ids:
                idx_dir = cdir / cid / "index"
                kb_dir = cdir / cid / "kb"
                if (idx_dir / "chunks.json").exists():
                    idx = Index.load(idx_dir, kb_dir if kb_dir.exists() else None)
                    idx.course_id = cid
                    for c in idx.chunks:
                        c["course_id"] = cid
                    indexes[cid] = idx
                elif cid == "default" and fallback_default and (C.INDEX_DIR / "chunks.json").exists():
                    indexes["default"] = Index.load(C.INDEX_DIR, C.KB_DIR)
                else:
                    raise RAGError(f"Индекс курса «{cid}» не найден ({idx_dir}).")
            return cls(indexes)

        if cdir.exists():
            for sub in sorted(cdir.iterdir()):
                idx_dir = sub / "index"
                if sub.is_dir() and (idx_dir / "chunks.json").exists():
                    kb_dir = sub / "kb"
                    idx = Index.load(idx_dir, kb_dir if kb_dir.exists() else None)
                    idx.course_id = sub.name
                    for c in idx.chunks:
                        c["course_id"] = sub.name
                    indexes[sub.name] = idx
        if not indexes and fallback_default and (C.INDEX_DIR / "chunks.json").exists():
            indexes["default"] = Index.load(C.INDEX_DIR, C.KB_DIR)
        if not indexes:
            raise RAGError("Индексы курсов не найдены. Сначала выполните: python build_index.py")
        return cls(indexes)

    def _active(self, course_ids: list[str] | None = None) -> list[Index]:
        if course_ids is None:
            return [self.indexes[cid] for cid in self.course_ids]
        return [self.indexes[cid] for cid in course_ids if cid in self.indexes]

    def search(self, query: str, k: int, course_ids: list[str] | None = None):
        active = self._active(course_ids)
        if not active:
            return []
        q = embed([query])[0]
        all_chunks: list[dict] = []
        dense_parts: list[np.ndarray] = []
        lex_parts: list[np.ndarray] = []
        for idx in active:
            all_chunks.extend(idx.chunks)
            dense_parts.append(idx.emb @ q)
            lex_parts.append(idx.bm25.scores(query))
        dense = np.concatenate(dense_parts) if dense_parts else np.array([], dtype=np.float32)
        lex = np.concatenate(lex_parts) if lex_parts else np.array([], dtype=np.float32)
        order = fuse(dense, lex, k) if C.HYBRID else np.argsort(-dense)[:k]
        return [(float(dense[i]), all_chunks[i]) for i in order]

    def search_bm25(self, query: str, k: int,
                    course_ids: list[str] | None = None) -> list[tuple[float, dict]]:
        active = self._active(course_ids)
        if not active:
            return []
        hits: list[tuple[float, dict]] = []
        for idx in active:
            hits.extend(idx.search_bm25(query, k))
        hits.sort(key=lambda x: x[0], reverse=True)
        return hits[:k]

    def get_chunk(self, chunk_id: str, course_id: str | None = None) -> dict | None:
        if course_id is not None:
            idx = self.indexes.get(course_id)
            return idx.get_chunk(chunk_id) if idx else None
        for idx in self.indexes.values():
            ch = idx.get_chunk(chunk_id)
            if ch is not None:
                return ch
        return None

    def get_document_sections(self, doc_id: str, course_id: str | None = None) -> list[dict]:
        if course_id is not None:
            idx = self.indexes.get(course_id)
            return idx.get_document_sections(doc_id) if idx else []
        out: list[dict] = []
        for idx in self.indexes.values():
            out.extend(idx.get_document_sections(doc_id))
        return out

# ----------------------------------------------------------------- ответ

def build_context(hits) -> str:
    return "\n\n".join(
        f"[Фрагмент {n}]\nИСТОЧНИК: {ref(c)}\nДокумент: «{c['doc_title']}»\nРаздел: «{c['section_title']}»\n{c['text']}"
        for n, (_, c) in enumerate(hits, 1))


def match_sources(raw_sources, hits) -> tuple[list[dict], list[str]]:
    """Сопоставляет ссылки модели с реально переданными фрагментами.

    Возвращает (уникальные найденные чанки, список невалидных строк-ссылок).
    """
    by_ref: dict[str, dict] = {}
    by_section_docs: dict[str, dict[str, dict]] = {}
    for _, c in hits:
        by_ref.setdefault(ref(c), c)
        by_section_docs.setdefault(c["section"], {}).setdefault(c["doc_id"], c)

    matched_chunks: list[dict] = []
    seen_refs: set[str] = set()
    invalid: list[str] = []

    for src in raw_sources if isinstance(raw_sources, list) else []:
        src = str(src)
        found: list[dict] = []
        for r_, c in by_ref.items():
            if re.search(re.escape(r_) + r"(?![\d.]*\d)", src):
                found.append(c)
        if not found:
            nums = re.findall(r"§\s*(\d+(?:\.\d+)*)", src) or re.findall(r"\d+(?:\.\d+)+", src)
            for n in nums:
                docs = by_section_docs.get(n)
                if not docs:
                    continue
                if len(docs) == 1:
                    found.append(next(iter(docs.values())))
                else:
                    for doc_id, c in docs.items():
                        if re.search(r"\b" + re.escape(doc_id) + r"\b", src):
                            found.append(c)
        if not found:
            invalid.append(src)
        for c in found:
            r_ = ref(c)
            if r_ not in seen_refs:
                seen_refs.add(r_)
                matched_chunks.append(c)

    return matched_chunks, invalid


def _merge_hits(primary, secondary, k: int):
    merged = []
    seen: set[str] = set()
    for pair in zip(primary, secondary):
        for item in pair:
            cid = item[1]["id"]
            if cid not in seen:
                seen.add(cid)
                merged.append(item)
                if len(merged) >= k:
                    return merged
    for item in [*primary, *secondary]:
        cid = item[1]["id"]
        if cid not in seen:
            seen.add(cid)
            merged.append(item)
            if len(merged) >= k:
                return merged
    return merged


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


def ask(question: str, index: Index | MultiIndex, k: int | None = None, min_score: float | None = None,
        model: str | None = None, history: list[str] | None = None,
        course_ids: list[str] | None = None) -> dict:
    k = k or C.TOP_K
    min_score = C.MIN_SCORE if min_score is None else min_score
    model = model or C.LLM_MODEL
    t0 = time.time()
    prev = [q.strip() for q in (history or []) if q and q.strip()][-C.HISTORY_TURNS:] if C.HISTORY_TURNS > 0 else []

    def _search(q_text: str):
        if isinstance(index, MultiIndex):
            return index.search(q_text, k, course_ids=course_ids)
        return index.search(q_text, k)

    hits_primary = _search(question)
    if prev:
        hits_hist = _search(" ".join(prev + [question]))
        hits = _merge_hits(hits_primary, hits_hist, k)
    else:
        hits = hits_primary
    res = {"question": question,
           "retrieved": [{"ref": ref(c), "section": c["section"], "score": round(s, 4),
                          "course_id": c.get("course_id", "default"),
                          "doc_id": c.get("doc_id", ""), "doc_title": c.get("doc_title", ""),
                          "section_title": c.get("section_title", ""), "chunk_id": c.get("id", "")}
                         for s, c in hits],
           "top_score": round(max(s for s, _ in hits), 4) if hits else 0.0,
           "gated": False, "status": "error", "answer": "", "evidence": [], "evidence_total": 0,
           "evidence_ok": 0, "sources": [], "source_sections": [], "sources_pretty": [],
           "sources_detail": [], "sources_invalid": [], "flags": [],
           "model": model, "kb_hash": index.meta.get("kb_hash", "")}
    if not hits or res["top_score"] < min_score:
        # ворота до LLM: ничего похожего в базе
        res.update(status="not_found", gated=True, latency=round(time.time() - t0, 2))
        return res

    course = C.COURSE_NAME or hits[0][1]["course"] or "учебный курс"
    history_block = (
        "ПРЕДЫДУЩИЕ ВОПРОСЫ СТУДЕНТА (только чтобы понять, о чём текущий вопрос; это НЕ источник фактов):\n"
        + "\n".join(f"- {q}" for q in prev) + "\n\n"
        if prev else ""
    )
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT.replace("{course}", course)},
        {"role": "user", "content": USER_TEMPLATE.format(
            context=build_context(hits), history_block=history_block, question=question)}]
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
    matched, invalid = match_sources(out.get("sources", []), hits)
    res["sources"] = [ref(c) for c in matched]
    res["source_sections"] = [c["section"] for c in matched]
    res["sources_pretty"] = [pretty(c) for c in matched]
    res["sources_detail"] = [
        {
            "ref": ref(c),
            "pretty": pretty(c),
            "course_id": c.get("course_id", "default"),
            "doc_id": c.get("doc_id", ""),
            "doc_title": c.get("doc_title", ""),
            "section": c.get("section", ""),
            "section_title": c.get("section_title", ""),
            "chunk_id": c.get("id", ""),
            "source": c.get("source", ""),
        }
        for c in matched
    ]
    res["sources_invalid"] = invalid

    # --- проверка цитат: есть ли они в контексте
    ev = [e for e in out.get("evidence", []) if isinstance(e, str) and e.strip()]
    texts = [c["text"] for _, c in hits]
    res["evidence"] = ev
    res["evidence_total"] = len(ev)
    res["evidence_ok"] = sum(1 for e in ev if any(phrase_hit(t, e, 0.8) for t in texts))

    if not matched:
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
