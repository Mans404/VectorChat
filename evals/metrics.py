"""Pure retrieval/answer metrics. No network, no DB: easy to unit test."""
import re
from typing import List, Optional


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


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
