"""05-C selection rule, tie-breaks, Pro fallback and deterministic bootstrap."""
import unittest
from decimal import Decimal

from src.agentroute.select import bootstrap, choose

PRO = 'single(premium)'


def cand(name, acc, cost, calls=1.0, family=None):
    n = 100
    correct = round(acc * n)
    return {'name': name, 'family': family or name.split('(')[0], 'accuracy': acc, 'correct': correct, 'tasks': n,
            'cost_usd': Decimal(cost), 'cost_per_correct': Decimal(cost) / correct if correct else None,
            'calls_per_task': calls}


class SelectTests(unittest.TestCase):

    def test_eligibility_and_choice(self):
        table = [cand(PRO, 0.70, '1.00'), cand('single(mid)', 0.60, '0.10'),        # too inaccurate
                 cand('cascade(a)', 0.695, '0.50', 1.3), cand('learned(0.5)', 0.69, '0.40', 1.0)]
        chosen, eligible = choose(table, PRO, margin=0.01)
        self.assertEqual(chosen['name'], 'learned(0.5)')                           # 0.69 >= 0.70 - 0.01
        self.assertNotIn('single(mid)', [c['name'] for c in eligible])

    def test_boundary_and_ties(self):
        table = [cand(PRO, 0.70, '1.00'), cand('cascade(a)', 0.69, '0.40', 1.4), cand('learned(0.5)', 0.69, '0.40', 1.0),
                 cand('agree(x)', 0.689, '0.10', 2.0)]                               # just below the margin
        chosen, eligible = choose(table, PRO, margin=0.01)
        self.assertEqual(chosen['name'], 'learned(0.5)')                           # same cost/correct: fewer calls
        self.assertNotIn('agree(x)', [c['name'] for c in eligible])

    def test_pro_fallback(self):
        table = [cand(PRO, 0.70, '1.00'), cand('single(mid)', 0.50, '0.10')]
        chosen, _ = choose(table, PRO, margin=0.01)
        self.assertEqual(chosen['name'], PRO)

    def test_bootstrap_deterministic(self):
        groups = [f'G{i // 3}' for i in range(60)]
        pol = [i % 2 == 0 for i in range(60)]
        pro = [i % 3 != 0 for i in range(60)]
        cost_pol = [Decimal('0.1')] * 60
        cost_pro = [Decimal('1')] * 60
        a = bootstrap(groups, pol, pro, cost_pol, cost_pro, resamples=500, seed=7)
        b = bootstrap(groups, pol, pro, cost_pol, cost_pro, resamples=500, seed=7)
        self.assertEqual(a, b)
        self.assertLessEqual(a['accuracy_diff_ci'][0], a['accuracy_diff'])
        self.assertGreaterEqual(a['accuracy_diff_ci'][1], a['accuracy_diff'])
        self.assertAlmostEqual(a['cost_ratio'], 0.1)


if __name__ == '__main__':
    unittest.main()
