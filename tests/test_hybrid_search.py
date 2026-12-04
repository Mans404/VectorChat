import asyncio
import logging
import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from controllers.NLPController import NLPController  # noqa: E402
from controllers.lexical import LEXICAL_CACHE  # noqa: E402


class FakeEmbeddingClient:
    def embed_text(self, text, document_type=None):
        return [0.1, 0.2, 0.3]


class FakeVectorDB:
    def __init__(self, results):
        self.results = results
        self.calls = 0

    async def search_by_vector(self, collection_name, vector, top_k):
        self.calls += 1
        return self.results


class FakeChunk:
    def __init__(self, chunk_id, text, metadata=None):
        self.chunk_id = chunk_id
        self.chunk_text = text
        self.chunk_metadata = metadata or {}


class FakeChunkModel:
    def __init__(self, chunks):
        self.chunks = chunks
        self.pages_read = 0

    async def get_total_chunks_count(self, project_id):
        return len(self.chunks)

    async def get_project_chunks(self, project_id, page_no=1, page_size=50):
        self.pages_read += 1
        start = (page_no - 1) * page_size
        return self.chunks[start:start + page_size]


CHUNKS = [
    FakeChunk(1, "وفي عام 1974، طوّر بول ويربوس خوارزمية الانتشار الخلفي للبيرسيبترونات.", {"heading": "ai/neural"}),
    FakeChunk(2, "في عام 1952 قامت ثورة يوليو في مصر، وتغيّر نظام الحكم بعدها.", {"heading": "eg/history"}),
    FakeChunk(3, "امتدت القاهرة في عهد الظاهر بيبرس وشيد جامع الظاهر في حي الحسينية.", {"heading": "cairo/mamluk"}),
]


def dense(chunk_id, score, text):
    return {"score": score, "chunk_id": chunk_id, "payload": {"text": text, "metadata": {}}}


def make_controller(dense_results, chunks=CHUNKS, hybrid=True, chunk_model=True, **settings):
    controller = NLPController.__new__(NLPController)
    controller.app_settings = SimpleNamespace(
        RETRIEVAL_SCORE_THRESHOLD=0.20,
        ARABIC_NORMALIZE=True,
        HYBRID_SEARCH=hybrid,
        HYBRID_LEXICAL_TOP_N=20,
        HYBRID_LEXICAL_PAGE_SIZE=200,
        HYBRID_RRF_K=60,
        HYBRID_DENSE_WEIGHT=1.0,
        HYBRID_LEXICAL_WEIGHT=1.5,
        **settings,
    )
    controller.embedding_client = FakeEmbeddingClient()
    controller.vectordb_client = FakeVectorDB(dense_results)
    controller.chunk_model = FakeChunkModel(chunks) if chunk_model else None
    controller.logger = logging.getLogger("test")
    return controller


# Two chunks that each hold one of the query's rare terms, and one unrelated chunk.
RESCUE_CHUNKS = [
    FakeChunk(1, "طوّر بول ويربوس خوارزمية الانتشار عام 1974.", {"heading": "ai"}),
    FakeChunk(2, "الانتشار الخلفي للبيرسيبترونات متعددة الطبقات.", {"heading": "ai2"}),
    FakeChunk(3, "ثورة يوليو في مصر عام 1952.", {"heading": "eg"}),
]

PROJECT = SimpleNamespace(project_id=3)


class HybridSearchTest(unittest.TestCase):
    def setUp(self):
        LEXICAL_CACHE.clear()

    def search(self, controller, text="مين طوّر خوارزمية الانتشار الخلفي؟", top_k=5):
        return asyncio.run(controller.search_vector_db_collection(project=PROJECT, text=text, top_k=top_k))

    def test_dense_order_is_kept_and_the_lexical_hit_is_appended(self):
        # dense only found the unrelated history chunk; the right chunk is not in the dense list at all.
        # The dense order stays as the embeddings produced it and the lexical rescue goes after it:
        # letting the lexical side re-rank is what lost the "أثر الذكاء الاصطناعي" question in batch 4.1.
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)])
        results = self.search(controller)
        self.assertEqual([r["chunk_id"] for r in results], [2, 1])
        self.assertEqual(results[0]["admitted_by"], "dense")
        self.assertIsNone(results[1]["dense_score"])          # came from the lexical side
        self.assertGreater(results[1]["lexical_score"], 0)
        self.assertEqual(results[1]["admitted_by"], "lexical")

    def test_score_threshold_argument_overrides_the_setting(self):
        low = [dense(1, 0.30, CHUNKS[1].chunk_text), dense(2, 0.10, CHUNKS[2].chunk_text)]
        controller = make_controller(low, hybrid=False)
        controller.app_settings.RETRIEVAL_SCORE_THRESHOLD = 0.42
        # default: the configured 0.42 filters both out
        self.assertIsNone(self.search(controller))
        # None behaves exactly like the default
        none = asyncio.run(controller.search_vector_db_collection(
            project=PROJECT, text="q", top_k=5, score_threshold=None))
        self.assertIsNone(none)
        # 0.0 returns the raw results with their true scores
        raw = asyncio.run(controller.search_vector_db_collection(
            project=PROJECT, text="q", top_k=5, score_threshold=0.0))
        self.assertEqual([round(r["score"], 2) for r in raw], [0.30, 0.10])

    def test_search_request_scheme_accepts_optional_score_threshold(self):
        from routes.schemes.nlp import SearchRequest
        self.assertIsNone(SearchRequest(text="q").score_threshold)
        self.assertEqual(SearchRequest(text="q", score_threshold=0.0).score_threshold, 0.0)
        self.assertEqual(SearchRequest(text="q", score_threshold=0.42).score_threshold, 0.42)
        for bad in (-0.1, 1.5):
            with self.assertRaises(ValueError):
                SearchRequest(text="q", score_threshold=bad)

    def test_empty_vector_store_still_means_no_results(self):
        # the vector store returned nothing at all -> no results (nothing to rescue from either)
        controller = make_controller([])
        self.assertIsNone(self.search(controller))

    def test_below_threshold_dense_is_rescued_when_a_rare_term_matches(self):
        # every dense hit is under the threshold, but the question names a term only one chunk contains,
        # so the lexical side may rescue that chunk instead of returning "no results"
        controller = make_controller([dense(2, 0.05, CHUNKS[1].chunk_text)])
        results = self.search(controller)
        self.assertEqual([r["chunk_id"] for r in results], [1])
        self.assertIsNone(results[0]["dense_score"])
        self.assertEqual(results[0]["admitted_by"], "lexical")

    def test_common_words_alone_do_not_rescue(self):
        # "عدد" and "سكان" are corpus-wide, so a BM25 hit built out of them is not evidence: this query
        # must stay empty even though the lexical index returns two chunks for it
        chunks = [FakeChunk(1, "عدد سكان مصر كبير جدا.", {"heading": "eg/pop"}),
                  FakeChunk(2, "عدد سكان القاهرة أكبر من سكان الإسكندرية.", {"heading": "cairo/pop"}),
                  FakeChunk(3, "ثورة يوليو في مصر عام 1952.", {"heading": "eg"})]
        controller = make_controller([], chunks=chunks)
        self.assertIsNone(self.search(controller, text="كام عدد سكان طوكيو دلوقتي؟"))

    def test_hybrid_off_keeps_the_dense_order_and_cosine_scores(self):
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)], hybrid=False)
        results = self.search(controller)
        self.assertEqual(results[0]["chunk_id"], 2)
        self.assertEqual(results[0]["score"], 0.61)

    def test_without_chunk_model_it_stays_dense_only(self):
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)], chunk_model=False)
        results = self.search(controller)
        self.assertEqual([r["chunk_id"] for r in results], [2])

    def test_no_lexical_match_falls_back_to_dense(self):
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)])
        results = self.search(controller, text="عاصمة أستراليا")
        self.assertEqual([r["chunk_id"] for r in results], [2])
        self.assertEqual(results[0]["score"], 0.61)

    def test_duplicate_text_from_the_two_lists_is_returned_once(self):
        # same chunk on both sides, and a lexical twin with identical text under a different id
        twins = [FakeChunk(9, CHUNKS[0].chunk_text, {"heading": "ai/neural"}),
                 FakeChunk(1, CHUNKS[0].chunk_text, {"heading": "ai/neural"})]
        controller = make_controller([dense(1, 0.55, CHUNKS[0].chunk_text)], chunks=twins)
        results = self.search(controller)
        self.assertEqual(len(results), 1)

    def test_duplicate_dense_text_keeps_the_higher_score(self):
        # same text twice in the dense list: dedupe must not raise and must keep the better score
        controller = make_controller([dense(5, 0.41, "نص مكرر عن القاهرة"),
                                      dense(6, 0.59, "نص مكرر عن القاهرة")])
        results = self.search(controller, text="القاهرة")
        twins = [r for r in results if r["payload"]["text"] == "نص مكرر عن القاهرة"]
        self.assertEqual(len(twins), 1)                  # the duplicate is gone
        self.assertEqual(twins[0]["chunk_id"], 6)        # and the higher-scoring twin survived
        self.assertEqual(twins[0]["dense_score"], 0.59)

    def test_only_one_rescue_enters_by_default(self):
        # two chunks each carry a different rare term of the query; only the better one may take a slot
        chunks = RESCUE_CHUNKS
        controller = make_controller([dense(3, 0.61, chunks[2].chunk_text)], chunks=chunks)
        results = self.search(controller)
        lexical_only = [r for r in results if r["dense_score"] is None]
        self.assertEqual(len(lexical_only), 1)
        self.assertEqual(lexical_only[0]["chunk_id"], 1)   # the best lexical hit got the slot
        self.assertEqual([r["chunk_id"] for r in results], [3, 1])

    def test_index_is_built_once_and_reused(self):
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)])
        self.search(controller)
        pages_after_first = controller.chunk_model.pages_read
        self.search(controller, text="مين طوّر خوارزمية الانتشار الخلفي؟")
        self.assertEqual(controller.chunk_model.pages_read, pages_after_first)

    def test_results_carry_the_response_fields(self):
        controller = make_controller([dense(2, 0.61, CHUNKS[1].chunk_text)])
        result = self.search(controller)[0]
        for key in ("score", "dense_score", "lexical_score", "chunk_id", "payload"):
            self.assertIn(key, result)
        self.assertIn("text", result["payload"])


if __name__ == "__main__":
    unittest.main()
