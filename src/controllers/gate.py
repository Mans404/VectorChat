"""Admission rule for the lexical (BM25) side of hybrid retrieval.

Batch 4.1 fused the dense and lexical rankings as equals, and the project-3 eval showed two failure
modes:

1. Rank-only fusion let weak lexical evidence outrank strong dense evidence. A lexical rank-1 slot is
   worth 1.2/(60+1) = 0.0197, which is more than a dense rank-2 slot at 1.0/(60+2) = 0.0161. So a chunk
   BM25 barely likes (0.23) beat the chunk the embeddings ranked second (0.52). That is how
   "إيه المقصود بأثر الذكاء الاصطناعي؟" lost "ذكاء اصطناعي / التطبيقات": the word that identifies that
   section ("أثر") is tokenized as "باثر" (the preposition ب is glued to it and hamza folds to alef), so
   it never matched the corpus, and the lexical list was pure "الذكاء الاصطناعي" noise.

2. The dense score gate ran first, so a chunk with an exact word match but a weak embedding could never
   enter at all ("الانتشار الخلفي", "سيزوستريس", "بيبرس" all sat under 0.36).

This module fixes both by giving the lexical side one job instead of two: it may RESCUE a query, never
re-rank one. The dense order is kept, and a lexical hit is only appended after it when it carries
evidence a reader would accept. A BM25 score alone is not that evidence: "كام عدد سكان طوكيو دلوقتي؟"
scores 0.56 against "مصر / خصائص السكان / السكان" because "سكان" is all over the corpus. What those
queries lack is a rare term, so the rule asks for one:

    the chunk must contain at least one query term with IDF >= MIN_ANCHOR_IDF, and that term must not be
    a function word or an interrogative (those are rare in this corpus by accident, not by meaning).

The test is cheap, needs no model, and can be explained to a user: the question named something the
document actually talks about. The constants live here rather than in config.py so the rule can be
tuned without touching settings or .env.
"""
import math
from typing import Dict, List, Sequence, Tuple

from .lexical import tokenize

# A query term counts as an anchor when the corpus uses it in only a handful of chunks. The bar is a
# fraction of the corpus's maximum IDF (a term that appears in exactly one chunk) so it means the same
# thing on a 60-chunk project and on a 600-chunk one. On the project-3 corpus (584 chunks, max IDF 5.96)
# 0.75 puts the bar at 4.47, which sits in the gap between corpus-wide vocabulary (سكان 3.8, جنيه 4.0,
# لغة 3.5) and terms that name one section (الانتشار 5.5, سيزوستريس 5.96, بيبرس 5.96, صاغ 5.5).
ANCHOR_IDF_RATIO = 0.75

# How many of the top lexical hits may rescue a query (and so how many rescues a result set can gain).
MAX_RESCUES = 1

# Floor on the BM25 score of a rescue: a hit that matched almost nothing is not evidence, even when one
# of its terms happens to be rare. Measured on the project-3 set: the three questions that need rescuing
# score 0.33 to 0.39, while the closest unanswerable ones score 0.14 ("اليابانية") and 0.22 ("الجنيه"),
# so 0.25 sits in the gap. Raise it if rescues start adding chunks to answers that were already fine.
RESCUE_MIN_SCORE = 0.25

# Function words and Egyptian interrogatives. They carry no content, so they must never be the reason a
# chunk is admitted. Written the way the tokenizer normalizes (ة -> ه, ى -> ي, أ -> ا).
STOPWORDS = frozenset("""
ايه فيه مين ليه ليش كام كم امتي متي ازاي كيف فين هل ما ماذا لماذا من في علي على عن الي إلى مع بين
بعد قبل خلال حسب نحو عند قد كان كانت يكون تكون هو هي هم هن ان أن او أو ثم لكن بل لا لم لن كل بعض غير
اكثر أكثر اقل أقل اهم أهم افضل أفضل احسن اول اي أي انهي أنهي هذا هذه ذلك تلك التي الذي الذين اللي ده دي
دول هنا هناك فيه فيها منه منها عليه عليها اليه إليه له لها بها به كما ايضا أيضا فقط جدا ذات ذو
عامل عام حول ضد دون سوي سوى بشان بشأن مقابل طبقا وفقا اما وان وإن فقد وقد وهو وهي وفي مثل مثلا
تقريبا حوالي
""".split())


def term_idf(index, term: str) -> float:
    """IDF of one term in a BM25Index (0.0 when the corpus never uses it)."""
    postings = index.postings.get(term)
    if not postings:
        return 0.0
    return math.log(1.0 + (index.n - len(postings) + 0.5) / (len(postings) + 0.5))


def anchor_idf_floor(index) -> float:
    """The IDF a term needs to count as rare in this corpus: a fraction of the IDF of a term that appears
    in exactly one chunk, so the bar scales with the corpus instead of being a magic number."""
    if not getattr(index, "n", 0):
        return 0.0
    max_idf = math.log(1.0 + (index.n - 0.5) / 1.5)   # df = 1 in BM25Index's IDF formula
    return ANCHOR_IDF_RATIO * max_idf


def anchor_terms(query: str, index) -> List[Tuple[str, float]]:
    """The query's rare content terms, rarest first: [(term, idf)]. Empty when the query has none."""
    floor = anchor_idf_floor(index)
    anchors = []
    for term in dict.fromkeys(tokenize(query)):
        if term in STOPWORDS or len(term) < 3:
            continue
        idf = term_idf(index, term)
        if idf >= floor:
            anchors.append((term, round(idf, 3)))
    anchors.sort(key=lambda kv: -kv[1])
    return anchors


def matched_anchors(text: str, anchors: Sequence[Tuple[str, float]]) -> List[str]:
    """Which of the query's anchor terms this chunk actually contains."""
    if not anchors:
        return []
    tokens = set(tokenize(text))
    return [term for term, _idf in anchors if term in tokens]


def select_rescues(index, lexical: Sequence[Tuple[int, float]], already: Sequence[int],
                   anchors: Sequence[Tuple[str, float]],
                   limit: int = MAX_RESCUES,
                   min_score: float = RESCUE_MIN_SCORE) -> List[Dict]:
    """Lexical hits that may enter a result set the dense side did not cover.

    Returns [{"chunk_id", "lexical_score", "anchor"}] best first. A hit qualifies when it is inside the
    top `limit` of the BM25 ranking, scores at least `min_score`, is not already among the dense results,
    and contains at least one anchor term.
    """
    chosen: List[Dict] = []
    if not anchors or limit <= 0:
        return chosen
    already_ids = set(already)
    for position, (chunk_id, score) in enumerate(lexical, start=1):
        if len(chosen) >= limit:
            break
        if position > limit or score < min_score or chunk_id in already_ids:
            continue
        hits = matched_anchors(index.texts[index.position[chunk_id]], anchors)
        if not hits:
            continue
        chosen.append({"chunk_id": chunk_id, "lexical_score": score, "anchor": hits[0]})
    return chosen
