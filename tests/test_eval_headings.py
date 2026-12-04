import os
import sys
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "evals"))

from metrics import (  # noqa: E402
    best_threshold,
    heading_match,
    heading_rank,
    normalize_heading,
    threshold_sweep,
)
from run_heading_eval import load_dataset, validate  # noqa: E402

DATASET = os.path.join(ROOT, "evals", "dataset_project3.jsonl")


class NormalizeHeadingTest(unittest.TestCase):
    def test_folds_tashkeel_and_letter_variants(self):
        self.assertEqual(normalize_heading("التعلّم العميق / التقييم"), normalize_heading("التعلم العميق / التقييم"))

    def test_ignores_spaces_around_separator(self):
        self.assertEqual(normalize_heading("مصر/الاقتصاد"), normalize_heading("مصر / الاقتصاد"))

    def test_empty(self):
        self.assertEqual(normalize_heading(None), "")
        self.assertEqual(normalize_heading(""), "")


class HeadingMatchTest(unittest.TestCase):
    def test_same_path_matches(self):
        self.assertTrue(heading_match("مصر / الاقتصاد / الزراعة", "مصر / الاقتصاد / الزراعة"))

    def test_different_section_does_not_match(self):
        self.assertFalse(heading_match("مصر / الاقتصاد / الصناعة", "مصر / الاقتصاد / الزراعة"))

    def test_different_article_does_not_match(self):
        self.assertFalse(heading_match("القاهرة / الثقافة / الفنون", "مصر / الثقافة / الفنون"))

    def test_partial_path_is_not_a_strict_match(self):
        self.assertFalse(heading_match("مصر / التاريخ / العصور الوسطى", "مصر / التاريخ"))

    def test_parent_child_is_tolerated(self):
        self.assertTrue(heading_match("مصر / التاريخ / العصور الوسطى", "مصر / التاريخ", tolerant=True))
        self.assertTrue(heading_match("مصر / التاريخ", "مصر / التاريخ / العصور الوسطى", tolerant=True))

    def test_missing_heading_never_matches(self):
        self.assertFalse(heading_match(None, "مصر / الاقتصاد"))
        self.assertFalse(heading_match("مصر / الاقتصاد", None))


class HeadingRankTest(unittest.TestCase):
    def test_rank_is_one_based(self):
        heads = ["مصر / الاقتصاد / الصناعة", "مصر / الاقتصاد / الزراعة"]
        self.assertEqual(heading_rank(heads, "مصر / الاقتصاد / الزراعة"), 2)

    def test_none_when_absent(self):
        self.assertIsNone(heading_rank(["مصر / الاقتصاد"], "القاهرة / التسمية"))

    def test_k_limits_the_search(self):
        heads = ["مصر / الاقتصاد", "القاهرة / التسمية"]
        self.assertIsNone(heading_rank(heads, "القاهرة / التسمية", k=1))
        self.assertEqual(heading_rank(heads, "القاهرة / التسمية", k=2), 2)

    def test_skips_results_without_metadata(self):
        heads = [None, "مصر / الاقتصاد"]
        self.assertEqual(heading_rank(heads, "مصر / الاقتصاد"), 2)


class ThresholdSweepTest(unittest.TestCase):
    ROWS = [
        {"answerable": True, "hit_score": 0.50, "top_score": 0.50},
        {"answerable": True, "hit_score": 0.30, "top_score": 0.30},
        {"answerable": True, "hit_score": None, "top_score": 0.40},   # right section never returned
        {"answerable": False, "hit_score": None, "top_score": 0.25},
        {"answerable": False, "hit_score": None, "top_score": None},  # nothing came back
    ]

    def test_counts_hits_and_junk_at_a_threshold(self):
        sweep = {c["threshold"]: c for c in threshold_sweep(self.ROWS, lo=0.20, hi=0.40, step=0.10)}
        self.assertEqual(sweep[0.20]["hits_kept"], 2)
        self.assertEqual(sweep[0.20]["junk_kept"], 1)
        self.assertEqual(sweep[0.30]["hits_kept"], 2)   # 0.30 >= 0.30 counts as kept
        self.assertEqual(sweep[0.40]["hits_kept"], 1)
        self.assertEqual(sweep[0.40]["junk_kept"], 0)

    def test_missing_scores_are_never_kept(self):
        sweep = threshold_sweep(self.ROWS, lo=0.20, hi=0.20, step=0.10)
        self.assertEqual(sweep[0]["hits_kept"], 2)      # the None hit_score is not counted
        self.assertEqual(sweep[0]["junk_kept"], 1)      # the None top_score is not counted

    def test_margin_is_a_difference_of_rates(self):
        sweep = threshold_sweep(self.ROWS, lo=0.20, hi=0.20, step=0.10)
        self.assertAlmostEqual(sweep[0]["margin"], round(2 / 3 - 1 / 2, 4))

    def test_best_threshold_maximises_the_margin(self):
        sweep = threshold_sweep(self.ROWS, lo=0.20, hi=0.50, step=0.10)
        best = best_threshold(sweep)
        # 0.30 keeps both hits (0.50, 0.30) and drops the 0.25 junk; 0.40 would drop a hit for nothing
        self.assertEqual(best["threshold"], 0.30)

    def test_ties_go_to_the_lowest_threshold(self):
        rows = [{"answerable": True, "hit_score": 0.50, "top_score": 0.50},
                {"answerable": False, "hit_score": None, "top_score": None}]
        best = best_threshold(threshold_sweep(rows, lo=0.20, hi=0.40, step=0.10))
        self.assertEqual(best["threshold"], 0.20)

    def test_no_unanswerable_questions_gives_no_margin(self):
        rows = [{"answerable": True, "hit_score": 0.50, "top_score": 0.50}]
        self.assertIsNone(best_threshold(threshold_sweep(rows)))


class DatasetTest(unittest.TestCase):
    def setUp(self):
        self.items = load_dataset(DATASET)

    def test_dataset_is_valid(self):
        self.assertEqual(validate(self.items), [])

    def test_size_and_balance(self):
        self.assertEqual(len(self.items), 30)
        answerable = [it for it in self.items if it["answerable"]]
        self.assertEqual(len(answerable), 26)
        self.assertEqual(len(self.items) - len(answerable), 4)

    def test_answerable_items_name_a_heading(self):
        for it in self.items:
            if it["answerable"]:
                self.assertTrue(it["expected_heading"])
                self.assertTrue(it["gold_answer"])

    def test_covers_several_articles(self):
        roots = {it["expected_heading"].split(" / ")[0] for it in self.items if it["answerable"]}
        self.assertGreaterEqual(len(roots), 5)

    def test_validate_flags_a_broken_item(self):
        broken = [{"question": "س", "answerable": True, "expected_heading": None},
                  {"question": "س", "answerable": False, "expected_heading": "مصر"}]
        problems = validate(broken)
        self.assertEqual(len(problems), 3)  # missing heading, duplicate question, unanswerable with heading


if __name__ == "__main__":
    unittest.main()
