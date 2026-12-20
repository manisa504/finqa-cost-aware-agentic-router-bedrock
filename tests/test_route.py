"""05-D executor: cheap success, escalation, abstention, deadline and budget skips, concurrency, duplicates,
uncertain calls. Offline, fake providers."""
import threading
import unittest
from decimal import Decimal

from src.agentroute.policy import Policy
from src.agentroute.providers import Response
from src.agentroute.route import Ledger, Router, Store

M = ('cheap', 'mid', 'premium')
PRICES = {'cheap': (Decimal('0.1'), Decimal('0.4')), 'mid': (Decimal('1'), Decimal('4')),
          'premium': (Decimal('3'), Decimal('15'))}
P95 = {'cheap': 100, 'mid': 200, 'premium': 500}
REQ = {'id': 'r', 'question': 'What were total revenues in 2009?', 'pre_text': [], 'post_text': [],
       'table': [['', '2009'], ['revenue', '1,500']]}
GOOD = '{"answer": 1500, "unit": "number"}'
UNSUPPORTED = '{"answer": 123.456, "unit": "number"}'


class Scripted:
    """Per-model scripted responses; counts calls; thread-safe."""

    def __init__(self, texts, error=None, delay=None, usage=True):
        self.texts, self.error, self.delay, self.usage = texts, error, delay, usage
        self.calls = []
        self.lock = threading.Lock()

    def invoke(self, model_id, prompt, task_id=None, attempt=1):
        if self.delay:
            self.delay.wait(2)
        with self.lock:
            self.calls.append(model_id)
        if self.error and model_id in self.error:
            return Response(error_type=self.error[model_id], input_tokens=None, output_tokens=None)
        if not self.usage:  # missing usage: the full reservation is charged
            return Response(text=self.texts[model_id], input_tokens=None, output_tokens=None, latency_ms=50)
        return Response(text=self.texts[model_id], input_tokens=1000, output_tokens=20, latency_ms=50)


def router(provider, policy=None, funds='1', clock=None):
    return Router(policy or Policy('cascade', M, order=(0, 1, 2)), provider, Ledger(Decimal(funds)), Store(),
                  PRICES, P95, predictor=lambda req: {'cheap': 0.9, 'mid': 0.8, 'premium': 0.9},
                  clock=clock or (lambda: 0.0))


class RouteTests(unittest.TestCase):

    def test_cheap_success(self):
        prov = Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD})
        r = router(prov)
        out = r.answer('q1', REQ, deadline_ms=10_000)
        self.assertEqual((out['status'], out['calls'], prov.calls), ('answered', ['cheap'], ['cheap']))
        self.assertFalse(out['low_confidence'])
        self.assertEqual(Decimal(out['cost_usd']), (1000 * PRICES['cheap'][0] + 20 * PRICES['cheap'][1]) / 10 ** 6)
        self.assertEqual(r.ledger.reserved, 0)

    def test_escalation_and_low_confidence(self):
        prov = Scripted({'cheap': UNSUPPORTED, 'mid': UNSUPPORTED, 'premium': UNSUPPORTED})
        out = router(prov).answer('q2', REQ, deadline_ms=10_000)
        self.assertEqual(out['calls'], ['cheap', 'mid', 'premium'])
        self.assertEqual(out['status'], 'answered')
        self.assertTrue(out['low_confidence'])

    def test_abstention(self):
        prov = Scripted({'cheap': '{"answer": null, "unit": "none"}', 'mid': 'no idea',
                         'premium': '{"answer": null, "unit": "none"}'})
        out = router(prov).answer('q3', REQ, deadline_ms=10_000)
        self.assertEqual(out['status'], 'abstained')
        self.assertEqual(len(out['calls']), 3)

    def test_deadline_skip(self):
        prov = Scripted({'cheap': UNSUPPORTED, 'mid': GOOD, 'premium': GOOD})
        out = router(prov).answer('q4', REQ, deadline_ms=150)  # cheap fits (p95 100), mid does not
        self.assertEqual(out['calls'], ['cheap'])
        self.assertEqual(out['skipped'], 'deadline')
        self.assertTrue(out['low_confidence'])
        none = router(Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD})).answer('q5', REQ, deadline_ms=50)
        self.assertEqual((none['status'], none['calls']), ('deadline', []))

    def test_budget_skip(self):
        prov = Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD})
        out = router(prov, funds='0.0000001').answer('q6', REQ, deadline_ms=10_000)
        self.assertEqual((out['status'], out['calls'], prov.calls), ('budget', [], []))

    def test_uncertain_fails_closed(self):
        prov = Scripted({'cheap': UNSUPPORTED, 'mid': GOOD, 'premium': GOOD}, error={'cheap': 'uncertain'})
        r = router(prov)
        out = r.answer('q7', REQ, deadline_ms=10_000)
        self.assertEqual((out['status'], prov.calls), ('uncertain', ['cheap']))
        self.assertGreater(r.ledger.spent, 0)   # reservation kept as the charge
        self.assertEqual(r.ledger.reserved, 0)

    def test_concurrent_budget(self):
        prov = Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD}, usage=False)
        policy = Policy('single', M, order=(2,))
        one = Router(policy, prov, Ledger(Decimal('1')), Store(), PRICES, P95,
                     predictor=lambda req: {}, clock=lambda: 0.0)._reserve_amount('premium', REQ)
        ledger = Ledger(one * 5 + one / 2)                      # funds for five worst-case premium calls
        r = Router(policy, prov, ledger, Store(), PRICES, P95, predictor=lambda req: {}, clock=lambda: 0.0)
        results, peak = [], []
        orig = ledger.reserve

        def spy(amount):
            token = orig(amount)
            peak.append(ledger.reserved + ledger.spent)
            return token
        ledger.reserve = spy
        threads = [threading.Thread(target=lambda i=i: results.append(r.answer(f'c{i}', REQ, 10_000))) for i in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertTrue(all(p <= ledger.funds for p in peak))
        self.assertLessEqual(ledger.spent, ledger.funds)
        self.assertEqual(sum(x['status'] == 'answered' for x in results), 5)
        self.assertEqual(sum(x['status'] == 'budget' for x in results), 15)

    def test_duplicate_events(self):
        gate = threading.Event()
        prov = Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD}, delay=gate)
        r = router(prov)
        results = []
        threads = [threading.Thread(target=lambda: results.append(r.answer('dup', REQ, 10_000))) for _ in range(5)]
        for t in threads:
            t.start()
        gate.set()
        for t in threads:
            t.join()
        again = r.answer('dup', REQ, 10_000)
        self.assertEqual(prov.calls, ['cheap'])
        self.assertTrue(all(x == again for x in results))


if __name__ == '__main__':
    unittest.main()


class RetryAndCrashTests(unittest.TestCase):
    """REVIEW 05 G1 (backoff between retries) and G2 (a crash releases the request id)."""

    def test_backoff_between_retries(self):
        class Throttle:
            def __init__(self):
                self.n = 0

            def invoke(self, model_id, prompt, task_id=None, attempt=1):
                self.n += 1
                if self.n < 3:
                    return Response(error_type='throttled', input_tokens=0, output_tokens=0)
                return Response(text=GOOD, input_tokens=10, output_tokens=5)
        sleeps = []
        r = Router(Policy('single', M, order=(0,)), Throttle(), Ledger(Decimal('1')), Store(), PRICES, P95,
                   predictor=lambda req: {}, clock=lambda: 0.0, sleep=sleeps.append)
        out = r.answer('t', REQ, deadline_ms=60_000)
        self.assertEqual(out['status'], 'answered')
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(2 <= sleeps[0] < 2.5 and 4 <= sleeps[1] < 4.5, sleeps)

    def test_backoff_counts_against_deadline(self):
        class Throttle:
            def invoke(self, model_id, prompt, task_id=None, attempt=1):
                return Response(error_type='throttled', input_tokens=0, output_tokens=0)
        now = [0.0]
        r = Router(Policy('single', M, order=(0,)), Throttle(), Ledger(Decimal('1')), Store(), PRICES, P95,
                   predictor=lambda req: {}, clock=lambda: now[0],
                   sleep=lambda s: now.__setitem__(0, now[0] + s))
        out = r.answer('d', REQ, deadline_ms=3_000)   # attempts 1-2 fit; the 4 s wait before 3 does not
        self.assertEqual(out['calls'], [])
        self.assertEqual(out['status'], 'deadline')

    def test_crash_releases_request_id(self):
        prov = Scripted({'cheap': GOOD, 'mid': GOOD, 'premium': GOOD})
        r = Router(Policy('single', M, order=(0,)), prov, Ledger(Decimal('1')), Store(), PRICES, {},
                   predictor=lambda req: {}, clock=lambda: 0.0)       # no p95 entry: internal error
        with self.assertRaises(KeyError):
            r.answer('x', REQ, 10_000)
        r.p95 = P95
        self.assertEqual(r.answer('x', REQ, 10_000)['status'], 'answered')  # re-executed, not a stored error
        self.assertEqual(prov.calls, ['cheap'])
