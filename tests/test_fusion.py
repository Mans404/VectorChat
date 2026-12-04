import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from controllers.fusion import rrf_fuse  # noqa: E402


class RRFTest(unittest.TestCase):
    def test_document_in_both_lists_wins(self):
        fused = rrf_fuse([[1, 2, 3], [3, 1, 2]], k=60)
        self.assertEqual(fused[0][0], 1)
        self.assertEqual(fused[1][0], 3)

    def test_weights_favour_the_heavier_list(self):
        equal = dict(rrf_fuse([[10, 11], [12, 13]], weights=[1, 1], k=60))
        self.assertAlmostEqual(equal[10], equal[12])
        heavy = dict(rrf_fuse([[10, 11], [12, 13]], weights=[1, 1.5], k=60))
        self.assertGreater(heavy[12], heavy[10])

    def test_scores_follow_the_formula(self):
        fused = dict(rrf_fuse([[5]], weights=[1.0], k=60))
        self.assertAlmostEqual(fused[5], 1 / 61)

    def test_top_n_cuts_the_list(self):
        self.assertEqual(len(rrf_fuse([[1, 2, 3], [4, 5]], top_n=2)), 2)

    def test_empty_lists(self):
        self.assertEqual(rrf_fuse([[], []]), [])
        self.assertEqual(rrf_fuse([[1]], weights=[1], k=0), [(1, 1.0)])

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            rrf_fuse([[1]], weights=[1, 2])
        with self.assertRaises(ValueError):
            rrf_fuse([[1]], k=-1)

    def test_ties_are_deterministic(self):
        first = rrf_fuse([[3], [4]], k=60)
        second = rrf_fuse([[4], [3]], k=60)
        self.assertEqual([cid for cid, _ in first], [cid for cid, _ in second])


if __name__ == "__main__":
    unittest.main()
