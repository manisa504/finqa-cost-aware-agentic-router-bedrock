"""08-E: the three-minute demo picks success, abstention and escalation from recorded runs; no model or AWS calls."""
import contextlib
import io
import socket
import unittest
from unittest import mock

from _support import ROOT
from src.agentroute import demo

HAVE_LOCAL = (ROOT / 'runs' / '03-dev-validation' / 'responses.jsonl').exists() and \
    (ROOT / 'data' / 'finqa' / 'train.json').exists()


def _no_network(*a, **k):
    raise AssertionError('the demo must not open network connections')


class DemoTests(unittest.TestCase):

    def run_demo(self, use_local):
        out = io.StringIO()
        with mock.patch.object(socket.socket, 'connect', _no_network), contextlib.redirect_stdout(out):
            cases = demo.cases(ROOT, use_local=use_local)
            demo.show(cases)
        return cases, out.getvalue()

    def test_without_local_files(self):
        cases, text = self.run_demo(use_local=False)
        self.assertEqual([c['kind'] for c in cases], ['success', 'abstention', 'escalation'])
        success, abstention, escalation = cases
        self.assertTrue(success['correct'])
        self.assertNotEqual(success['final_model'], 'us.amazon.nova-pro-v1:0')      # a cheap model answered
        self.assertEqual(abstention['status'], 'abstained')
        self.assertIn('not the frozen policy', escalation['label'])
        self.assertIn('escalation_rate', escalation)                                 # summary only, no ids
        self.assertIn('not the frozen policy', text)
        self.assertIn('frozen policy never escalated', text)

    def test_fixed_rule_is_deterministic(self):
        a, _ = self.run_demo(use_local=False)
        b, _ = self.run_demo(use_local=False)
        self.assertEqual([c.get('task_id') for c in a], [c.get('task_id') for c in b])

    @unittest.skipUnless(HAVE_LOCAL, 'local responses and raw FinQA not present')
    def test_with_local_files(self):
        cases, text = self.run_demo(use_local=True)
        escalation = cases[2]
        self.assertGreater(len(escalation['calls']), 1)                             # it really escalated
        self.assertIn('question', escalation)
        self.assertIn('Question:', text)


if __name__ == '__main__':
    unittest.main()
