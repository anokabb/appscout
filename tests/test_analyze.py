import unittest

from appscout.analyze import score_app


class ScoreTests(unittest.TestCase):
    def test_small_high_grossing_beats_big_low_grossing(self):
        good, _ = score_app(5, None, 300, 3.8, 500, None, 200, 25000)
        bad, _ = score_app(150, 10, 24000, 4.8, 10, None, 200, 25000)
        self.assertGreater(good, bad)

    def test_momentum_weight_only_with_history(self):
        _, c1 = score_app(10, 50, 1000, 4.0, 100, None, 200, 25000)
        _, c2 = score_app(10, 50, 1000, 4.0, 100, 20, 200, 25000)
        self.assertNotIn("momentum", c1)
        self.assertIn("momentum", c2)

    def test_score_in_range(self):
        s, _ = score_app(1, None, 0, 1.0, 5000, 100, 200, 25000)
        self.assertTrue(0 <= s <= 1)


if __name__ == "__main__":
    unittest.main()
