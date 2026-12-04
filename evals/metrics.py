"""Pure retrieval/answer metrics. No network, no DB: easy to unit test."""
import os
import re
import sys
from typing import List, Optional

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "utils"))
from arabic import normalize_arabic  # noqa: E402


def normalize(text: str) -> str:
    # aggressive Arabic folding so spelling variants (hamza, ة/ه, ى/ي, tashkeel) do not cause false misses
    return re.sub(r"\s+", " ", normalize_arabic(text or "", aggressive=True)).strip().lower()


def first_hit_rank(retrieved_texts: List[str], gold_keys: List[str]) -> Optional[int]:
    """1-based rank of the first retrieved chunk containing any gold key phrase, else None."""
    keys = [normalize(k) for k in gold_keys if k and k.strip()]
    for i, text in enumerate(retrieved_texts, start=1):
        t = normalize(text)
        if any(k in t for k in keys):
            return i
    return None


def hit_at_k(rank: Optional[int], k: int) -> float:
    return 1.0 if rank is not None and rank <= k else 0.0


def reciprocal_rank(rank: Optional[int]) -> float:
    return 1.0 / rank if rank else 0.0


def key_recall_at_k(retrieved_texts: List[str], gold_keys: List[str], k: int) -> float:
    """Share of gold key phrases found in the top-k chunks (for multi-chunk questions)."""
    keys = [normalize(x) for x in gold_keys if x and x.strip()]
    if not keys:
        return 0.0
    joined = " ".join(normalize(t) for t in retrieved_texts[:k])
    return sum(1 for key in keys if key in joined) / len(keys)



def normalize_heading(heading: str) -> str:
    """'التعلّم العميق / التقييم' -> 'التعلم العميق/التقييم' (Arabic-folded, no spaces around '/')."""
    if not heading:
        return ""
    parts = [normalize_arabic(p, aggressive=True).strip() for p in str(heading).split("/")]
    return "/".join(p for p in parts if p)


def heading_match(retrieved: Optional[str], expected: Optional[str], tolerant: bool = False) -> bool:
    """Does a retrieved chunk's heading path point at the expected section?

    tolerant=False: the whole path must match after normalization.
    tolerant=True : also accept a parent/child relationship ('مصر / التاريخ' vs 'مصر / التاريخ / العصور الوسطى'),
                    which is how a near-miss shows up when a section was split into sub-sections.
    """
    r, e = normalize_heading(retrieved), normalize_heading(expected)
    if not r or not e:
        return False
    if r == e:
        return True
    if not tolerant:
        return False
    return r.startswith(e + "/") or e.startswith(r + "/")


def heading_rank(retrieved_headings: List[Optional[str]], expected: Optional[str],
                 k: Optional[int] = None, tolerant: bool = False) -> Optional[int]:
    """1-based rank of the first result whose heading is in the expected section, else None."""
    for i, h in enumerate(retrieved_headings, start=1):
        if k is not None and i > k:
            break
        if heading_match(h, expected, tolerant=tolerant):
            return i
    return None


def threshold_sweep(rows: List[dict], lo: float = 0.20, hi: float = 0.60, step: float = 0.02) -> List[dict]:
    """What each candidate RETRIEVAL_SCORE_THRESHOLD would keep.

    rows: dicts with 'answerable' (bool), 'hit_score' (score of the best result from the right section,
    or None when that section was not returned) and 'top_score' (best score of any result, None for no
    results). A threshold keeps an answerable question when the right section scored at least that much,
    and keeps junk when an unanswerable question's best result did.
    """
    ans = [r for r in rows if r["answerable"]]
    unans = [r for r in rows if not r["answerable"]]
    out = []
    steps = int(round((hi - lo) / step)) + 1
    for i in range(steps):
        t = round(lo + i * step, 2)   # integer stepping: 0.1 + 0.2 must not become 0.30000000000000004
        hits = sum(1 for r in ans if r["hit_score"] is not None and r["hit_score"] >= t - 1e-9)
        junk = sum(1 for r in unans if r["top_score"] is not None and r["top_score"] >= t - 1e-9)
        out.append({
            "threshold": t,
            "hits_kept": hits,
            "junk_kept": junk,
            "n_answerable": len(ans),
            "n_unanswerable": len(unans),
            "margin": round(hits / len(ans) - junk / len(unans), 4) if ans and unans else None,
        })
    return out


ALWAYS_KEPT = 99.0   # a hit found by the lexical side has no cosine: no dense threshold can remove it


def sweep_rows(items: List[dict]):
    """Build threshold_sweep input from RAW scores (the server asked with score_threshold=0).

    items: dicts with 'answerable', 'raw_ok' (the raw call returned results carrying a cosine),
    'raw_top' (best raw cosine of any result), 'raw_hit' (best raw cosine of the right section or None) and
    'lexical_hit' (the right section was returned by the lexical side in the normal call).
    Returns (rows, supported). supported is False unless EVERY question has raw scores: if the server ignored
    score_threshold (old code) or a call failed, the sweep would silently treat missing scores as "nothing
    passes", which is the bug this replaces.
    """
    supported = bool(items) and all(it.get("raw_ok") for it in items)
    rows = []
    for it in items:
        hit = it.get("raw_hit")
        if hit is None and it.get("lexical_hit"):
            hit = ALWAYS_KEPT
        rows.append({"answerable": it["answerable"], "hit_score": hit, "top_score": it.get("raw_top")})
    return rows, supported


def best_threshold(sweep: List[dict]):
    """Candidate with the best (hits kept - junk kept); ties go to the lowest threshold, which keeps more."""
    usable = [c for c in sweep if c["margin"] is not None]
    if not usable:
        return None
    return max(usable, key=lambda c: (c["margin"], -c["threshold"]))


def summarize(rows: List[dict], ks=(1, 3, 5, 10)) -> dict:
    """rows: dicts with 'answerable' (bool), 'rank' (int|None), 'n_results' (int)."""
    ans = [r for r in rows if r["answerable"]]
    unans = [r for r in rows if not r["answerable"]]
    out = {"n_answerable": len(ans), "n_unanswerable": len(unans)}
    for k in ks:
        out[f"hit@{k}"] = round(sum(hit_at_k(r["rank"], k) for r in ans) / len(ans), 4) if ans else None
    out["mrr"] = round(sum(reciprocal_rank(r["rank"]) for r in ans) / len(ans), 4) if ans else None
    # An unanswerable question is handled well when retrieval returns nothing above the threshold.
    out["correct_empty_on_unanswerable"] = (
        round(sum(1 for r in unans if r["n_results"] == 0) / len(unans), 4) if unans else None
    )
    out["wrongly_empty_on_answerable"] = (
        round(sum(1 for r in ans if r["n_results"] == 0) / len(ans), 4) if ans else None
    )
    return out
