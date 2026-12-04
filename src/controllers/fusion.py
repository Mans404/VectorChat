"""Rank fusion for hybrid retrieval.

Dense scores (cosine similarity) and lexical scores (BM25) live on different scales, so they are not
added directly. Reciprocal Rank Fusion uses only the ranks:

    score(d) = sum over lists L of  weight_L / (k + rank_L(d))

That needs no calibration and is the standard cheap way to combine two retrievers. The lexical list
carries a slightly higher default weight (1.2 vs 1.0) for two reasons: it is the side that catches rare
terms and proper names the embeddings miss, and unequal weights remove exact ties at the top, where a
dense #1 and a lexical #1 would otherwise score identically. Raising the weight or the lexical list
length makes the lexical side louder, which helps when its top hit is right and hurts when it is not;
HYBRID_MAX_LEXICAL_ONLY caps how many purely lexical chunks can enter the results for the same reason.
"""
from typing import Dict, List, Optional, Sequence, Tuple


def rrf_fuse(ranked_lists: Sequence[Sequence], weights: Optional[Sequence[float]] = None,
             k: int = 60, top_n: Optional[int] = None) -> List[Tuple[object, float]]:
    """Fuse ranked id lists (best first). Returns [(id, fused_score)] best first, ties by id order."""
    if k < 0:
        raise ValueError("k must be >= 0")
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        raise ValueError("weights must have one entry per ranked list")

    fused: Dict[object, float] = {}
    for ranking, weight in zip(ranked_lists, weights):
        for rank, item in enumerate(ranking, start=1):
            fused[item] = fused.get(item, 0.0) + weight / (k + rank)

    ordered = sorted(fused.items(), key=lambda kv: (-kv[1], str(kv[0])))
    return ordered[:top_n] if top_n else ordered
