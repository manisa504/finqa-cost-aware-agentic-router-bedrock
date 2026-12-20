"""04-D probability metrics against hand-computed values."""
import math
import unittest

from src.agentroute.metrics import auc, brier, ece, log_loss, reliability, reliability_svg


class MetricTests(unittest.TestCase):
    P = [0.1, 0.4, 0.35, 0.8]
    Y = [0, 0, 1, 1]

    def test_brier(self):
        self.assertAlmostEqual(brier(self.P, self.Y), (0.01 + 0.16 + 0.4225 + 0.04) / 4)

    def test_log_loss(self):
        want = -(math.log(0.9) + math.log(0.6) + math.log(0.35) + math.log(0.8)) / 4
        self.assertAlmostEqual(log_loss(self.P, self.Y), want)
        self.assertTrue(math.isfinite(log_loss([0.0, 1.0], [1, 0])))  # clipped, not inf

    def test_auc(self):
        self.assertAlmostEqual(auc(self.P, self.Y), 0.75)
        self.assertAlmostEqual(auc([0.5, 0.5], [0, 1]), 0.5)  # ties count half
        self.assertIsNone(auc([0.2, 0.3], [1, 1]))           # undefined with one class

    def test_ece_and_bins(self):
        # bins of width 0.1: 0.1 -> bin 1, 0.4 and 0.35 -> bins 4 and 3, 0.8 -> bin 8; 1.0 goes to the last bin
        want = (abs(0.1 - 0) + abs(0.4 - 0) + abs(0.35 - 1) + abs(0.8 - 1)) / 4
        self.assertAlmostEqual(ece(self.P, self.Y), want)
        bins = reliability([1.0, 0.95], [1, 0])
        self.assertEqual([b['n'] for b in bins if b['n']], [2])
        self.assertEqual(bins[-1]['n'], 2)
        self.assertEqual(sum(b['n'] for b in reliability(self.P, self.Y)), 4)

    def test_svg(self):
        svg = reliability_svg(reliability(self.P, self.Y), 'model-x')
        self.assertTrue(svg.startswith('<svg') and svg.rstrip().endswith('</svg>'))
        self.assertIn('model-x', svg)


if __name__ == '__main__':
    unittest.main()
