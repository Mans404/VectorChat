import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "evals"))
from metrics import (first_hit_rank, hit_at_k, reciprocal_rank, key_recall_at_k, summarize,
                     sweep_rows, threshold_sweep, best_threshold, ALWAYS_KEPT)


class MetricsTest(unittest.TestCase):
    def test_rank_and_normalization(self):
        texts = ["nothing here", "The Refund   Policy is 30 days", "other"]
        self.assertEqual(first_hit_rank(texts, ["refund policy"]), 2)
        self.assertIsNone(first_hit_rank(texts, ["warranty"]))
        self.assertIsNone(first_hit_rank(texts, []))
        self.assertIsNone(first_hit_rank(texts, [""]))

    def test_hit_mrr(self):
        self.assertEqual(hit_at_k(2, 1), 0.0)
        self.assertEqual(hit_at_k(2, 3), 1.0)
        self.assertEqual(hit_at_k(None, 10), 0.0)
        self.assertEqual(reciprocal_rank(4), 0.25)
        self.assertEqual(reciprocal_rank(None), 0.0)

    def test_key_recall(self):
        texts = ["alpha beta", "gamma"]
        self.assertEqual(key_recall_at_k(texts, ["alpha", "gamma"], 1), 0.5)
        self.assertEqual(key_recall_at_k(texts, ["alpha", "gamma"], 2), 1.0)

    def test_summary(self):
        rows = [
            {"answerable": True, "rank": 1, "n_results": 5},
            {"answerable": True, "rank": None, "n_results": 0},
            {"answerable": False, "rank": None, "n_results": 0},
            {"answerable": False, "rank": None, "n_results": 2},
        ]
        s = summarize(rows)
        self.assertEqual(s["hit@1"], 0.5)
        self.assertEqual(s["mrr"], 0.5)
        self.assertEqual(s["correct_empty_on_unanswerable"], 0.5)
        self.assertEqual(s["wrongly_empty_on_answerable"], 0.5)


class HonestSweepTest(unittest.TestCase):
    def items(self):
        return [
            {"answerable": True, "raw_ok": True, "raw_top": 0.60, "raw_hit": 0.60, "lexical_hit": False},
            {"answerable": True, "raw_ok": True, "raw_top": 0.43, "raw_hit": 0.43, "lexical_hit": False},
            {"answerable": True, "raw_ok": True, "raw_top": 0.30, "raw_hit": None, "lexical_hit": True},
            {"answerable": False, "raw_ok": True, "raw_top": 0.40, "raw_hit": None, "lexical_hit": False},
            {"answerable": False, "raw_ok": True, "raw_top": 0.20, "raw_hit": None, "lexical_hit": False},
        ]

    def test_sweep_uses_raw_scores_below_the_server_threshold(self):
        rows, ok = sweep_rows(self.items())
        self.assertTrue(ok)
        sweep = {c["threshold"]: c for c in threshold_sweep(rows)}
        # junk with raw top 0.40 is kept up to 0.40 and gone from 0.42
        self.assertEqual(sweep[0.40]["junk_kept"], 1)
        self.assertEqual(sweep[0.42]["junk_kept"], 0)
        # the lexical hit is kept at every threshold; the 0.43 hit drops at 0.44
        self.assertEqual(sweep[0.42]["hits_kept"], 3)
        self.assertEqual(sweep[0.44]["hits_kept"], 2)
        best = best_threshold(threshold_sweep(rows))
        self.assertEqual(best["threshold"], 0.42)

    def test_lexical_hit_is_always_kept(self):
        rows, _ = sweep_rows(self.items())
        self.assertEqual(rows[2]["hit_score"], ALWAYS_KEPT)

    def test_unsupported_when_any_raw_call_has_no_scores(self):
        items = self.items()
        items[3] = dict(items[3], raw_ok=False, raw_top=None)   # server ignored score_threshold / empty answer
        _, ok = sweep_rows(items)
        self.assertFalse(ok)
        self.assertFalse(sweep_rows([])[1])


if __name__ == "__main__":
    unittest.main()
