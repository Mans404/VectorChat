"""Lexical (BM25) retrieval over one project's chunks, computed in Python.

Why this exists: dense embeddings alone miss rare Arabic terms and proper names that appear verbatim in
exactly one chunk ("الانتشار الخلفي", "الظاهر بيبرس"), because an 800-character chunk's vector is an
average of everything the chunk says. A BM25 ranking over the same chunk texts finds those chunks, so
the two rankings are fused (see fusion.py).

The index is built from the project's chunks and cached per project; it is rebuilt when the project's
chunk count changes (a re-process) and can be dropped with LexicalIndexCache.clear(). Building costs one
pass over the chunk texts: fine for the sizes this app handles today (thousands of chunks, a few ms per
query). Past roughly 50k chunks, move this into Postgres full-text with a normalized tsvector column and
a GIN index instead of holding the index in memory.
"""
import math
import re
import threading
from collections import Counter
from typing import Dict, List, Optional, Sequence, Tuple

from utils.arabic import normalize_arabic

# Arabic letters, Latin letters, digits and underscore survive; everything else separates tokens.
_WORD = re.compile(r"[^\w\u0600-\u06FF]+", re.UNICODE)
# Arabic punctuation sits inside the \u0600-\u06FF block, so "سيزوستريس؟" would stay one token and never
# match "سيزوستريس" in the corpus. Split on it before splitting on the general separator.
_ARABIC_PUNCT = re.compile("[\u060C\u061B\u061F\u066A-\u066D\u06D4\u06DD\u06DE\u06E9\uFD3E\uFD3F]")


def tokenize(text: str) -> List[str]:
    """Word tokens after Arabic normalization: no tashkeel, alef/ya/ta-marbuta folded, no punctuation."""
    if not text:
        return []
    normalized = _ARABIC_PUNCT.sub(" ", normalize_arabic(text, aggressive=True).lower())
    return [t for t in _WORD.split(normalized) if len(t) > 1 or t.isdigit()]


class BM25Index:
    """Okapi BM25 over a fixed set of chunks. search() returns normalized scores in [0, 1]."""

    def __init__(self, docs: Sequence[Tuple[int, str, Optional[dict]]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.ids: List[int] = []
        self.texts: List[str] = []
        self.metadatas: List[Optional[dict]] = []
        self.lengths: List[int] = []
        self.postings: Dict[str, List[Tuple[int, int]]] = {}
        self.position: Dict[int, int] = {}

        for chunk_id, text, metadata in docs:
            tokens = tokenize(text)
            term_freqs = Counter(tokens)
            pos = len(self.ids)
            self.ids.append(chunk_id)
            self.texts.append(text)
            self.metadatas.append(metadata)
            self.lengths.append(len(tokens))
            self.position[chunk_id] = pos
            for term, count in term_freqs.items():
                self.postings.setdefault(term, []).append((pos, count))

        self.n = len(self.ids)
        self.avgdl = (sum(self.lengths) / self.n) if self.n else 0.0
        self._idf = {
            term: math.log(1.0 + (self.n - len(posting) + 0.5) / (len(posting) + 0.5))
            for term, posting in self.postings.items()
        }

    def __len__(self) -> int:
        return self.n

    def search(self, query: str, top_n: int = 20) -> List[Tuple[int, float]]:
        """[(chunk_id, score)] best first. Score is BM25 divided by the best score this query could reach,
        so 1.0 means "every query term appears in this chunk as often as its length allows"."""
        terms = [t for t in dict.fromkeys(tokenize(query)) if t in self.postings]
        if not terms or not self.n:
            return []

        max_possible = sum(self._idf[t] * (self.k1 + 1) for t in terms)
        if max_possible <= 0:
            return []

        avgdl = self.avgdl or 1.0
        scores: Dict[int, float] = {}
        for term in terms:
            idf = self._idf[term]
            for pos, freq in self.postings[term]:
                dl = self.lengths[pos] or 1
                scores[pos] = scores.get(pos, 0.0) + idf * (freq * (self.k1 + 1)) / (
                    freq + self.k1 * (1 - self.b + self.b * dl / avgdl)
                )

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], self.ids[kv[0]]))
        return [(self.ids[pos], round(score / max_possible, 4)) for pos, score in ranked[:top_n]]

    def as_result(self, chunk_id: int) -> dict:
        """The chunk as a result payload (same shape the vector store returns)."""
        pos = self.position[chunk_id]
        return {"chunk_id": chunk_id, "text": self.texts[pos], "metadata": self.metadatas[pos]}


class LexicalIndexCache:
    """One index per project, keyed by chunk count so a re-process invalidates it."""

    def __init__(self):
        self._entries: Dict[int, Tuple[int, BM25Index]] = {}
        self._lock = threading.Lock()

    def get(self, project_id: int, chunk_count: int) -> Optional[BM25Index]:
        with self._lock:
            entry = self._entries.get(project_id)
            if entry and entry[0] == chunk_count:
                return entry[1]
            return None

    def put(self, project_id: int, chunk_count: int, index: BM25Index) -> None:
        with self._lock:
            self._entries[project_id] = (chunk_count, index)

    def clear(self, project_id: Optional[int] = None) -> None:
        with self._lock:
            if project_id is None:
                self._entries.clear()
            else:
                self._entries.pop(project_id, None)


LEXICAL_CACHE = LexicalIndexCache()
