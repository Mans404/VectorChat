import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from controllers import gate  # noqa: E402
from controllers.lexical import BM25Index, tokenize  # noqa: E402

# 20 chunks: "سيزوستريس" and the interrogative "ايه" each appear once, "سكان" appears in 15 of them.
DOCS = [(i, f"نص رقم {i} عن مصر وتاريخها الطويل.", {"heading": f"eg/{i}"}) for i in range(1, 21)]
DOCS[0] = (1, "قناة سيزوستريس حُفرت في عهد سنوسرت الثالث.", {"heading": "eg/canal"})
DOCS[1] = (2, "ايه عدد سكان القاهرة القديمة.", {"heading": "cairo/pop"})
for i in range(3, 17):
    DOCS[i - 1] = (i, f"عدد سكان المحافظة رقم {i} في مصر.", {"heading": f"eg/pop{i}"})


def make_index():
    return BM25Index(DOCS)


class AnchorTest(unittest.TestCase):
    def setUp(self):
        self.index = make_index()

    def test_floor_scales_with_corpus_size(self):
        small = BM25Index([(1, "نص", {}), (2, "نص اخر", {})])
        self.assertGreater(gate.anchor_idf_floor(self.index), gate.anchor_idf_floor(small))
        self.assertEqual(gate.anchor_idf_floor(BM25Index([])), 0.0)

    def test_rare_term_is_an_anchor_and_a_common_one_is_not(self):
        anchors = dict(gate.anchor_terms("إيه قناة سيزوستريس وعدد سكان مصر؟", self.index))
        self.assertIn("سيزوستريس", anchors)
        self.assertNotIn("سكان", anchors)          # in 15 of 20 chunks: corpus-wide vocabulary
        self.assertNotIn("عدد", anchors)

    def test_interrogatives_never_anchor_even_when_rare(self):
        # "ايه" appears in exactly one chunk, so its IDF is high, but it carries no content
        self.assertIn("ايه", self.index.postings)
        self.assertNotIn("ايه", dict(gate.anchor_terms("ايه عدد سكان القاهرة؟", self.index)))

    def test_absent_term_is_not_an_anchor(self):
        self.assertEqual(gate.anchor_terms("إيه عاصمة أستراليا؟", self.index), [])

    def test_matched_anchors_reports_the_terms_the_chunk_contains(self):
        anchors = gate.anchor_terms("إيه قناة سيزوستريس؟", self.index)
        self.assertEqual(sorted(gate.matched_anchors(DOCS[0][1], anchors)), ["سيزوستريس", "قناه"])
        self.assertEqual(gate.matched_anchors(DOCS[5][1], anchors), [])


class SelectRescueTest(unittest.TestCase):
    def setUp(self):
        self.index = make_index()
        self.anchors = gate.anchor_terms("إيه قناة سيزوستريس؟", self.index)

    def test_hit_without_an_anchor_is_refused(self):
        lexical = [(5, 0.55)]                       # high score, but no rare term in the chunk
        self.assertEqual(gate.select_rescues(self.index, lexical, [], self.anchors), [])

    def test_hit_with_an_anchor_is_accepted(self):
        chosen = gate.select_rescues(self.index, [(1, 0.30)], [], self.anchors)
        self.assertEqual([c["chunk_id"] for c in chosen], [1])
        self.assertEqual(chosen[0]["anchor"], "قناه")   # both rare terms matched; the first is reported

    def test_only_the_top_hit_may_rescue_by_default(self):
        lexical = [(1, 0.30), (2, 0.29)]
        self.assertEqual(len(gate.select_rescues(self.index, lexical, [], self.anchors)), 1)

    def test_cap_can_be_raised(self):
        # two chunks, each holding a different rare term of the query
        docs = [(1, "قناة سيزوستريس القديمة.", {}), (2, "سنوسرت الثالث ملك مصر.", {})]
        docs += [(i, f"نص رقم {i} عن مصر.", {}) for i in range(3, 21)]
        index = BM25Index(docs)
        anchors = gate.anchor_terms("سيزوستريس سنوسرت", index)
        self.assertEqual({a for a, _ in anchors}, {"سيزوستريس", "سنوسرت"})
        lexical = [(1, 0.40), (2, 0.30)]
        self.assertEqual(len(gate.select_rescues(index, lexical, [], anchors)), 1)
        self.assertEqual([c["chunk_id"] for c in gate.select_rescues(index, lexical, [], anchors, limit=2)],
                         [1, 2])

    def test_low_score_is_refused(self):
        self.assertEqual(gate.select_rescues(self.index, [(1, 0.05)], [], self.anchors), [])

    def test_chunk_already_in_the_dense_results_is_not_added_twice(self):
        self.assertEqual(gate.select_rescues(self.index, [(1, 0.30)], [1], self.anchors), [])

    def test_no_anchors_means_no_rescue(self):
        self.assertEqual(gate.select_rescues(self.index, [(1, 0.90)], [], []), [])


class PunctuationTest(unittest.TestCase):
    def test_arabic_punctuation_does_not_glue_to_the_word(self):
        # before this fix "سيزوستريس؟" was one token and never matched "سيزوستريس" in the corpus
        self.assertEqual(tokenize("إيه قناة سيزوستريس؟"), ["ايه", "قناه", "سيزوستريس"])
        self.assertEqual(tokenize("القاهرة، مصر؛ النيل."), ["القاهره", "مصر", "النيل"])


if __name__ == "__main__":
    unittest.main()
