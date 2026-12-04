import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from controllers.lexical import BM25Index, LexicalIndexCache, tokenize  # noqa: E402

DOCS = [
    (1, "وفي عام 1974، طوّر بول ويربوس خوارزمية الانتشار الخلفي للبيرسيبترونات متعددة الطبقات.", {"heading": "ai"}),
    (2, "في عام 1952 قامت ثورة يوليو في مصر، وتغيّر نظام الحكم بعدها.", {"heading": "eg"}),
    (3, "التعلّم العميق فرع من تعلّم الآلة يستخدم شبكات عصبية متعددة الطبقات.", {"heading": "dl"}),
    (4, "نهر النيل أطول نهر في العالم، وطوله حوالي 6670 كيلومتر.", {"heading": "nile"}),
]


class TokenizeTest(unittest.TestCase):
    def test_removes_tashkeel_and_punctuation(self):
        self.assertEqual(tokenize("التَّعلّمُ العميق!"), ["التعلم", "العميق"])

    def test_folds_letter_variants(self):
        self.assertEqual(tokenize("مصطفى"), tokenize("مصطفي"))
        self.assertEqual(tokenize("حياة"), tokenize("حياه"))

    def test_drops_single_letters_but_keeps_digits(self):
        self.assertNotIn("و", tokenize("و النيل"))
        self.assertIn("1974", tokenize("عام 1974"))

    def test_empty(self):
        self.assertEqual(tokenize(""), [])
        self.assertEqual(tokenize(None), [])


class BM25Test(unittest.TestCase):
    def setUp(self):
        self.index = BM25Index(DOCS)

    def test_len_and_as_result(self):
        self.assertEqual(len(self.index), 4)
        chunk = self.index.as_result(2)
        self.assertEqual(chunk["chunk_id"], 2)
        self.assertEqual(chunk["metadata"], {"heading": "eg"})
        self.assertIn("يوليو", chunk["text"])

    def test_rare_term_finds_the_right_chunk(self):
        hits = self.index.search("مين طوّر خوارزمية الانتشار الخلفي؟")
        self.assertEqual(hits[0][0], 1)

    def test_tashkeel_in_document_matches_plain_query(self):
        hits = self.index.search("التعلم العميق")
        self.assertEqual(hits[0][0], 3)

    def test_scores_are_normalized_to_one_or_less(self):
        for _, score in self.index.search("نهر النيل طوله"):
            self.assertLessEqual(score, 1.0)
            self.assertGreater(score, 0.0)

    def test_no_matching_term_returns_nothing(self):
        self.assertEqual(self.index.search("عاصمة أستراليا"), [])

    def test_empty_query_and_empty_index(self):
        self.assertEqual(self.index.search(""), [])
        self.assertEqual(len(BM25Index([])), 0)
        self.assertEqual(BM25Index([]).search("نهر"), [])

    def test_top_n_limits_results(self):
        hits = self.index.search("عام مصر النيل التعلم", top_n=2)
        self.assertEqual(len(hits), 2)

    def test_ordering_is_deterministic_for_equal_scores(self):
        docs = [(7, "نهر النيل", None), (3, "نهر النيل", None)]
        index = BM25Index(docs)
        self.assertEqual([cid for cid, _ in index.search("النيل")], [3, 7])   # tie broken by chunk_id


class CacheTest(unittest.TestCase):
    def test_reuses_the_index_for_the_same_chunk_count(self):
        cache = LexicalIndexCache()
        index = BM25Index(DOCS)
        cache.put(3, 4, index)
        self.assertIs(cache.get(3, 4), index)

    def test_rebuilds_when_the_chunk_count_changes(self):
        cache = LexicalIndexCache()
        cache.put(3, 4, BM25Index(DOCS))
        self.assertIsNone(cache.get(3, 5))

    def test_clear_one_or_all(self):
        cache = LexicalIndexCache()
        cache.put(1, 1, BM25Index(DOCS))
        cache.put(2, 1, BM25Index(DOCS))
        cache.clear(1)
        self.assertIsNone(cache.get(1, 1))
        self.assertIsNotNone(cache.get(2, 1))
        cache.clear()
        self.assertIsNone(cache.get(2, 1))


if __name__ == "__main__":
    unittest.main()
