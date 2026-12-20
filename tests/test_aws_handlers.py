"""07-B submit/status and 07-D route handlers (offline: stand-in AWS clients, scripted fake model provider)."""
import base64
import contextlib
import io
import json
import unittest
from decimal import Decimal

from _fake_aws import FakeDynamo, FakeS3, FakeSFN
from _support import ROOT
from src.agentroute import aws_handlers as h
from src.agentroute.policy import Policy
from src.agentroute.pricing import load_prices
from src.agentroute.providers import FakeProvider

SENTINEL = 'ZQX-SECRET-7731'
MODELS = ('fake-economy', 'fake-premium')


def submission(request_id='AAL/2013/page_172.pdf-1', **extra):
    body = {'request_id': request_id, 'question': f'what is the change in revenue {SENTINEL}?',
            'pre_text': ['revenue rose'], 'table': [['', '2013', '2012'], ['revenue', '107', '100']],
            'post_text': []}
    body.update(extra)
    return body


def event(body, b64=False):
    raw = body if isinstance(body, (bytes, str)) else json.dumps(body)
    raw = raw.encode() if isinstance(raw, str) else raw
    if b64:
        return {'body': base64.b64encode(raw).decode(), 'isBase64Encoded': True}
    return {'body': raw.decode('utf-8', 'replace'), 'isBase64Encoded': False}


def clients():
    return h.Clients(ddb=FakeDynamo(), s3=FakeS3(), sfn=FakeSFN(), tasks_table='tasks', ledger_table='ledger',
                     bucket='bucket', state_machine_arn='arn:aws:states:us-east-2:000000000000:stateMachine:sm',
                     policy_sha256='f' * 64)


class _Quiet(unittest.TestCase):
    """Keep handler log lines out of the test output (REVIEW 07 G5); tests that inspect logs capture their own."""

    def setUp(self):
        self._quiet = contextlib.redirect_stdout(io.StringIO())
        self._quiet.__enter__()

    def tearDown(self):
        self._quiet.__exit__(None, None, None)


class SubmitStatusTests(_Quiet):
    """07-B"""

    def test_submit_and_status(self):
        c = clients()
        r = h.submit(event(submission()), clients=c)
        self.assertEqual(r['statusCode'], 202)
        body = json.loads(r['body'])
        self.assertEqual(body['status'], 'queued')
        self.assertEqual(body['task_key'], h.task_key('AAL/2013/page_172.pdf-1'))
        self.assertEqual(len(c.sfn.executions), 1)
        self.assertEqual(json.loads(next(iter(c.sfn.executions.values()))), {'task_key': body['task_key']})
        s = h.status({'pathParameters': {'task_key': body['task_key']}}, clients=c)
        self.assertEqual((s['statusCode'], json.loads(s['body'])['status']), (200, 'queued'))
        self.assertEqual(h.status({'pathParameters': {'task_key': '0' * 64}}, clients=c)['statusCode'], 404)
        self.assertEqual(h.status({'pathParameters': {'task_key': '../x'}}, clients=c)['statusCode'], 404)

    def test_invalid_submissions(self):
        c = clients()
        cases = {
            'label key': submission(answer='7'),
            'program key': submission(program='subtract(107, 100)'),
            'unknown key': submission(note='x'),
            'missing key': {k: v for k, v in submission().items() if k != 'table'},
            'bad id': submission(request_id='a b'),
            'long id': submission(request_id='a' * 129),
            'blank question': submission(question='  '),
            'non-string cell': submission(table=[['a', 1]]),
            'deadline too small': submission(deadline_ms=99),
            'deadline too large': submission(deadline_ms=30_001),
            'deadline not int': submission(deadline_ms=True),
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.assertEqual(h.submit(event(body), clients=c)['statusCode'], 400)
        for name, raw in {'oversize': json.dumps(submission(pre_text=['x' * 70_000])),
                          'not json': '{', 'duplicate key': '{"request_id": "a", "request_id": "b"}',
                          'NaN': json.dumps(submission()).replace('"revenue rose"', 'NaN'),
                          'not an object': '[1]'}.items():
            with self.subTest(name):
                self.assertEqual(h.submit(event(raw), clients=c)['statusCode'], 400)
        self.assertEqual(c.sfn.executions, {})
        self.assertEqual(c.s3.objects, {})

    def test_duplicates(self):
        c = clients()
        self.assertEqual(h.submit(event(submission()), clients=c)['statusCode'], 202)
        again = h.submit(event(submission(), b64=True), clients=c)
        self.assertEqual(again['statusCode'], 202)                                   # same body: same task
        self.assertEqual(len(c.sfn.executions), 1)                                   # one execution per id
        changed = submission(question='a different question?')
        self.assertEqual(h.submit(event(changed), clients=c)['statusCode'], 409)     # same id, other body
        self.assertEqual(len(c.s3.objects), 1)                                       # original request kept


class RouteTests(_Quiet):
    """07-D"""

    def runtime(self, provider, funds='1.00', tau=0.5):
        prices = load_prices(ROOT / 'fixtures' / 'prices_fixture.json')
        return h.Runtime(policy=Policy('learned', MODELS, tau=tau), policy_sha256='f' * 64,
                         predictor=lambda req: {'fake-economy': 0.9, 'fake-premium': 0.9},
                         prices=prices['models'], p95_ms={m: 100 for m in MODELS}, max_tokens=512,
                         provider=provider, budget_usd=Decimal(funds), deadline_ms=30_000)

    def submit_and_route(self, provider, sub=None, funds='1.00', fault=False):
        c = clients()
        key = json.loads(h.submit(event(sub or submission()), clients=c)['body'])['task_key']
        logs = io.StringIO()
        with contextlib.redirect_stdout(logs):
            out = h.route({'task_key': key}, clients=c, runtime=self.runtime(provider, funds), fault_injection=fault)
        status = json.loads(h.status({'pathParameters': {'task_key': key}}, clients=c)['body'])
        return c, key, out, status, logs.getvalue()

    def answer(self, text=None):
        text = text or f'{{"answer": 7, "unit": "number"}} {SENTINEL}'
        return FakeProvider({'default': {'text': text, 'input_tokens': 1000, 'output_tokens': 20, 'latency_ms': 90,
                                         'wall_latency_ms': 100, 'stop_reason': 'end_turn', 'error_type': None}})

    def test_answered_and_redacted_logs(self):
        provider = self.answer()
        c, key, out, status, logs = self.submit_and_route(provider)
        self.assertEqual(out, {'task_key': key, 'status': status['status']})       # no text in SFN history
        self.assertIn(status['status'], ('answered', 'abstained'))
        self.assertEqual(status['policy_sha256'], 'f' * 64)
        self.assertTrue(logs.strip())
        self.assertNotIn(SENTINEL, logs)                                           # no question or answer text
        self.assertNotIn('revenue', logs)
        for line in logs.splitlines():
            json.loads(line)
        again_calls = provider.calls
        h.route({'task_key': key}, clients=c, runtime=self.runtime(provider))
        self.assertEqual(provider.calls, again_calls)                              # idempotent: no second call

    def test_budget_and_deadline(self):
        _, _, _, status, _ = self.submit_and_route(self.answer(), funds='0.000001')
        self.assertEqual(status['status'], 'budget')
        _, _, _, status, _ = self.submit_and_route(self.answer(), sub=submission(deadline_ms=1000))
        self.assertIn(status['status'], ('answered', 'abstained'))                 # 100 ms p95 fits 1 s
        c = clients()
        key = json.loads(h.submit(event(submission(deadline_ms=1000)), clients=c)['body'])['task_key']
        rt = self.runtime(self.answer())
        rt.p95_ms = {m: 5000 for m in MODELS}                                      # cannot fit the deadline
        with contextlib.redirect_stdout(io.StringIO()):
            h.route({'task_key': key}, clients=c, runtime=rt)
        self.assertEqual(json.loads(h.status({'pathParameters': {'task_key': key}}, clients=c)['body'])['status'],
                         'deadline')

    def test_parity_mode(self):
        provider = self.answer()
        rt = self.runtime(provider)
        out = h.route({'parity_requests': [submission(), submission(question='other?')]}, clients=clients(), runtime=rt)
        self.assertEqual(out['policy_sha256'], 'f' * 64)
        self.assertEqual(out['probabilities'], [{'fake-economy': 0.9, 'fake-premium': 0.9}] * 2)
        self.assertEqual(provider.calls, 0)                                        # no model call
        with self.assertRaises(ValueError):
            h.route({'parity_requests': [submission(answer='7')]}, clients=clients(), runtime=rt)

    def test_uncertain_is_not_retried(self):
        provider = FakeProvider({'default': {'error_type': 'uncertain'}})
        _, _, _, status, _ = self.submit_and_route(provider)
        self.assertEqual(status['status'], 'uncertain')
        self.assertEqual(provider.calls, 1)

    def test_fault_injection_raises_for_catch(self):
        c = clients()
        key = json.loads(h.submit(event(submission(request_id='fault-1')), clients=c)['body'])['task_key']
        with self.assertRaises(RuntimeError):
            h.route({'task_key': key}, clients=c, runtime=self.runtime(self.answer()), fault_injection=True)
        key2 = json.loads(h.submit(event(submission(request_id='other-1')), clients=c)['body'])['task_key']
        with contextlib.redirect_stdout(io.StringIO()):
            h.route({'task_key': key2}, clients=c, runtime=self.runtime(self.answer()), fault_injection=True)


if __name__ == '__main__':
    unittest.main()
