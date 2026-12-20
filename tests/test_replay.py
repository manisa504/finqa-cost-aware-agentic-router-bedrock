"""05-A label-free decisions, 05-B replay of every family on a hand-built trace."""
import copy
import unittest
from decimal import Decimal

from src.agentroute.policy import Policy, candidates
from src.agentroute.replay import replay

M = ('cheap', 'mid', 'premium')
GOOD_Q = {'id': 'a', 'question': 'What were total revenues in 2009?', 'pre_text': [], 'post_text': [],
          'table': [['', '2009'], ['revenue', '1,500'], ['other', '20']]}
PCT_Q = {'id': 'b', 'question': 'What was the percent change in revenue?', 'pre_text': [], 'post_text': [],
         'table': [['', '2009', '2008'], ['revenue', '1,500', '1,200']]}


def resp(answer, unit='number', correct=False, cost='0.001', latency=100):
    text = None if answer is None else '{"answer": %s, "unit": "%s"}' % (answer, unit)
    return {'text': text, 'correct': correct, 'strict_correct': correct, 'cost': Decimal(cost), 'latency_ms': latency}


def trace():
    """Task a: cheap right (supported). Task b: cheap gives an unsupported number, mid and premium right."""
    return [
        {'task_id': 'a', 'group': 'A/2009', 'request': GOOD_Q, 'p': {'cheap': 0.9, 'mid': 0.8, 'premium': 0.9},
         'models': {'cheap': resp(1500, correct=True, cost='0.001'), 'mid': resp(1500, correct=True, cost='0.002'),
                    'premium': resp(1500, correct=True, cost='0.020')}},
        {'task_id': 'b', 'group': 'B/2009', 'request': PCT_Q, 'p': {'cheap': 0.2, 'mid': 0.6, 'premium': 0.7},
         'models': {'cheap': resp(31.7, 'percent', cost='0.001'), 'mid': resp(25, 'percent', True, '0.002'),
                    'premium': resp(25, 'percent', True, '0.020', latency=300)}},
    ]


class ReplayTests(unittest.TestCase):

    def check(self, policy, calls, correct, cost):
        out = replay(policy, trace())
        self.assertEqual([r['calls'] for r in out['rows']], calls, policy.name)
        self.assertEqual(out['correct'], correct, policy.name)
        self.assertEqual(out['cost_usd'], Decimal(cost), policy.name)
        return out

    def test_families(self):
        self.check(Policy('single', M, order=(2,)), [['premium'], ['premium']], 2, '0.040')
        self.check(Policy('rule', M), [['mid'], ['premium']], 2, '0.022')
        out = self.check(Policy('cascade', M, order=(0, 1, 2)), [['cheap'], ['cheap', 'mid']], 2, '0.004')
        self.assertEqual(out['escalation_rate'], 0.5)
        self.check(Policy('agree', M, pair=(0, 1), fallback=('call', 2)),
                   [['cheap', 'mid'], ['cheap', 'mid', 'premium']], 2, '0.026')
        self.check(Policy('agree', M, pair=(0, 1), fallback=('member', 1)),
                   [['cheap', 'mid'], ['cheap', 'mid']], 2, '0.006')
        self.check(Policy('learned', M, tau=0.5), [['cheap'], ['mid']], 2, '0.003')
        self.check(Policy('learned', M, tau=0.95), [['premium'], ['premium']], 2, '0.040')
        self.check(Policy('learned_cascade', M, tau=0.5), [['cheap'], ['mid']], 2, '0.003')

    def test_latency_replay(self):
        out = replay(Policy('agree', M, pair=(0, 1), fallback=('call', 2)), trace())
        self.assertEqual([r['latency_ms'] for r in out['rows']], [100, 400])  # pair in parallel, then premium

    def test_label_free(self):
        flipped = copy.deepcopy(trace())
        for task in flipped:
            for r in task['models'].values():
                r['correct'] = not r['correct']
                r['strict_correct'] = not r['strict_correct']
        for policy in candidates(M):
            a, b = replay(policy, trace()), replay(policy, flipped)
            self.assertEqual([r['calls'] for r in a['rows']], [r['calls'] for r in b['rows']], policy.name)
            self.assertEqual([r['final_model'] for r in a['rows']], [r['final_model'] for r in b['rows']])

    def test_candidates(self):
        names = [p.name for p in candidates(M)]
        self.assertEqual(len(names), len(set(names)))
        self.assertIn('single(premium)', names)
        self.assertEqual(sum(n.startswith('learned(') for n in names), 11)


if __name__ == '__main__':
    unittest.main()
