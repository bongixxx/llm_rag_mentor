"""Гибридный поиск: смысловой (эмбеддинги) + по ключевым словам (BM25), объединение через RRF."""
import collections
import math

import numpy as np

from textmatch import stems

STOP = {"как", "что", "так", "это", "для", "при", "или", "его", "ее", "их", "какие", "какой", "какая",
        "какое", "чем", "чего", "где", "зачем", "почему", "из", "на", "по", "от", "до", "не", "ни",
        "же", "ли", "бы", "они", "она", "оно", "быть", "есть", "этот", "эта", "эти", "который"}


def tokens(s: str) -> list[str]:
    return [w for w in stems(s, 5) if w not in STOP and len(w) > 1]


class BM25:
    def __init__(self, chunks: list[dict]):
        # заголовок раздела учитываем дважды: он сильно помогает на вопросах-определениях
        self.docs = [tokens(c["section_title"] + " " + c["section_title"] + " " + c["text"]) for c in chunks]
        self.tf = [collections.Counter(d) for d in self.docs]
        self.n = len(self.docs)
        self.avg = sum(map(len, self.docs)) / max(self.n, 1)
        self.df = collections.Counter(w for d in self.docs for w in set(d))

    def scores(self, query: str, k1: float = 1.5, b: float = 0.75) -> np.ndarray:
        out = np.zeros(self.n, dtype=np.float32)
        for w in tokens(query):
            if w not in self.df:
                continue
            idf = math.log(1 + (self.n - self.df[w] + 0.5) / (self.df[w] + 0.5))
            for i, tf in enumerate(self.tf):
                f = tf.get(w, 0)
                if f:
                    out[i] += idf * f * (k1 + 1) / (f + k1 * (1 - b + b * len(self.docs[i]) / self.avg))
        return out


def fuse(dense: np.ndarray, lex: np.ndarray, k: int, rrf: int = 60,
         w_lex: float = 2.0, reserve: int = 2) -> np.ndarray:
    """Индексы top-k фрагментов.
    1) `reserve` лучших по ключевым словам фрагментов включаются всегда: точное совпадение терминов
       не должно теряться из-за слабой смысловой оценки;
    2) остальные места заполняются по сумме обратных рангов (RRF), причём ключевые слова весят w_lex раз больше.
    """
    d_rank = np.argsort(np.argsort(-dense))
    l_rank = np.argsort(np.argsort(-lex))
    fused = 1.0 / (rrf + d_rank + 1) + np.where(lex > 0, w_lex / (rrf + l_rank + 1), 0.0)
    chosen = [int(i) for i in np.argsort(-lex)[:reserve] if lex[i] > 0]
    for i in np.argsort(-fused):
        if len(chosen) >= k:
            break
        if int(i) not in chosen:
            chosen.append(int(i))
    return np.array(chosen[:k])
