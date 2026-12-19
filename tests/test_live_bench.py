"""03-B pricing, 03-C budget, 03-D journal/resume, 03-E dry run, 03-F guards. Offline, stub providers."""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from _support import ROOT, run_module
from src.agentroute.bench import BenchError, plan_run, run_bench
from src.agentroute.pricing import PricingError, load_prices
from src.agentroute.providers import FakeProvider, Response
from test_bench import GOOD, setup_data

PRICES = ROOT / 'fixtures' / 'prices_fixture.json'
MODELS = ['fake-economy', 'fake-premium']


def live_prices(tmp, models=None):
    doc = {'label': 'Test snapshot (not FIXTURE)', 'source': 'unit test', 'retrieved': '2026-12-19',
           'region': 'us-east-2', 'currency': 'USD',
           'models': models or {'fake-economy': {'input_per_million': '0.10', 'output_per_million': '0.40'},
                                'fake-premium': {'input_per_million': '3.00', 'output_per_million': '15.00'}}}
    path = Path(tmp) / 'prices.json'
    path.write_text(json.dumps(doc))
    return path


class LiveLikeProvider(FakeProvider):
    """A fake that claims to be a live provider, to exercise live-only guards offline."""
    name = 'bedrock'
    max_tokens = 512


def read_journal(run_dir):
    return [json.loads(x) for x in (Path(run_dir) / 'journal.jsonl').read_text().splitlines()]


class PricingTests(unittest.TestCase):
    """03-B"""

    def test_malformed_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bad in ({'models': {'m': {'input_per_million': '-1', 'output_per_million': '1'}}},
                        {'models': {'m': {'input_per_million': 'abc', 'output_per_million': '1'}}},
                        {'models': {'m': {'input_per_million': '1'}}},
                        {'models': {}}):
                with self.subTest(bad=bad):
                    path = Path(tmp) / 'p.json'
                    path.write_text(json.dumps(dict(bad, label='x')))
                    with self.assertRaises(PricingError):
                        load_prices(path)
            path.write_text('not json')
            with self.assertRaises(PricingError):
                load_prices(path)

    def test_live_snapshot_requires_provenance(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = live_prices(tmp)
            self.assertEqual(load_prices(path, live=True)['region'], 'us-east-2')
            with self.assertRaises(PricingError):
                load_prices(PRICES, live=True)  # FIXTURE label and no retrieval date
            doc = json.loads(path.read_text())
            del doc['retrieved']
            path.write_text(json.dumps(doc))
            with self.assertRaises(PricingError):
                load_prices(path, live=True)

    def test_missing_model_stops_before_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            provider = LiveLikeProvider({'default': GOOD})
            with self.assertRaises(BenchError):
                run_bench(data, manifest, excl, 'pilot', provider, load_prices(live_prices(tmp), live=True),
                          ['fake-economy', 'other-model'], run_dir=Path(tmp) / 'run', ceiling=Decimal('5'))
            self.assertEqual(provider.calls, 0)


class BudgetTests(unittest.TestCase):
    """03-C"""

    def test_budget_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            prices = load_prices(live_prices(tmp), live=True)
            plan = plan_run(data, manifest, excl, 'pilot', prices, MODELS, max_tokens=512, max_retries=2)
            # room for the first (economy) call only: the premium call that follows must be refused
            ceiling = Decimal(plan['calls'][0]['reservation_usd']) + Decimal('0.0000001')
            provider = LiveLikeProvider({'default': GOOD})
            out = run_bench(data, manifest, excl, 'pilot', provider, prices, MODELS,
                            run_dir=Path(tmp) / 'run', ceiling=ceiling)
            journal = read_journal(Path(tmp) / 'run')
        run = json.loads(out['run.json'])
        self.assertEqual(run['status'], 'budget_stop')
        self.assertEqual(provider.calls, 1)
        spent = reserved = Decimal(0)
        for rec in journal:  # spent + reserved never exceeds the ceiling at any step
            if rec['type'] == 'intent':
                reserved = Decimal(rec['reservation_usd'])
                self.assertLessEqual(spent + reserved, ceiling)
            elif rec['type'] == 'attempt':
                spent += Decimal(rec['budget_charge_usd'])
        self.assertLessEqual(Decimal(run['spent_usd']), ceiling)

    def test_missing_usage_charges_reservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            prices = load_prices(live_prices(tmp), live=True)
            provider = LiveLikeProvider({'default': dict(GOOD, input_tokens=None)})
            run_bench(data, manifest, excl, 'pilot', provider, prices, ['fake-economy'],
                      run_dir=Path(tmp) / 'run', ceiling=Decimal('5'))
            journal = read_journal(Path(tmp) / 'run')
        intents = [r for r in journal if r['type'] == 'intent']
        attempts = [r for r in journal if r['type'] == 'attempt']
        for intent, attempt in zip(intents, attempts):
            self.assertIsNone(attempt['est_usd'])
            self.assertEqual(attempt['budget_charge_usd'], intent['reservation_usd'])


class JournalTests(unittest.TestCase):
    """03-D"""

    def test_resume_does_not_rebill(self):
        class Crashing(LiveLikeProvider):
            def invoke(self, model_id, prompt, *, task_id, attempt):
                if self.calls == 3:
                    raise KeyboardInterrupt  # simulates a killed process
                return super().invoke(model_id, prompt, task_id=task_id, attempt=attempt)

        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            prices = load_prices(live_prices(tmp), live=True)
            run_dir = Path(tmp) / 'run'
            with self.assertRaises(KeyboardInterrupt):
                run_bench(data, manifest, excl, 'pilot', Crashing({'default': GOOD}), prices, MODELS,
                          run_dir=run_dir, ceiling=Decimal('5'))
            # the 4th call had its intent written but never completed: an uncertain call
            resumed = LiveLikeProvider({'default': GOOD})
            with self.assertRaises(BenchError) as ctx:
                run_bench(data, manifest, excl, 'pilot', resumed, prices, MODELS,
                          run_dir=run_dir, ceiling=Decimal('5'))
            self.assertIn('uncertain call', str(ctx.exception))
            self.assertEqual(resumed.calls, 0)
            out = run_bench(data, manifest, excl, 'pilot', resumed, prices, MODELS,
                            run_dir=run_dir, ceiling=Decimal('5'), mark_uncertain_as_error=True)
            self.assertEqual(resumed.calls, 6 - 4)  # 3 earlier calls kept, 1 uncertain marked, 2 new
            journal = read_journal(run_dir)
        tasks = [json.loads(x) for x in out['tasks.jsonl'].decode().splitlines()]
        self.assertEqual(len(tasks), 6)
        uncertain = [r for r in journal if r['type'] == 'attempt' and r['error_type'] == 'uncertain']
        self.assertEqual(len(uncertain), 1)
        self.assertEqual(json.loads(out['run.json'])['status'], 'complete')

    def test_journal_belongs_to_one_experiment(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            prices = load_prices(live_prices(tmp), live=True)
            run_dir = Path(tmp) / 'run'
            run_bench(data, manifest, excl, 'pilot', LiveLikeProvider({'default': GOOD}), prices,
                      ['fake-economy'], run_dir=run_dir, ceiling=Decimal('5'))
            with self.assertRaises(BenchError) as ctx:
                run_bench(data, manifest, excl, 'pilot', LiveLikeProvider({'default': GOOD}), prices,
                          MODELS, run_dir=run_dir, ceiling=Decimal('5'))
        self.assertIn('different experiment', str(ctx.exception))

    def test_backoff_between_retries(self):
        throttled = {'text': None, 'input_tokens': 0, 'output_tokens': 0, 'latency_ms': 5,
                     'error_type': 'throttled'}
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            sleeps = []
            script = {'default': GOOD, 'responses': [dict(throttled, task_id=pilot[0], model_id='fake-economy', attempt=n)
                                                     for n in (1, 2)]}
            run_bench(data, manifest, excl, 'pilot', LiveLikeProvider(script),
                      load_prices(live_prices(tmp), live=True), ['fake-economy'],
                      run_dir=Path(tmp) / 'run', ceiling=Decimal('5'), sleep=sleeps.append)
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(2 <= sleeps[0] < 3 and 4 <= sleeps[1] < 5, sleeps)


class GuardTests(unittest.TestCase):
    """03-E dry run, 03-F guards"""

    def test_dry_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            prices = load_prices(live_prices(tmp), live=True)
            plan = plan_run(data, manifest, excl, 'pilot', prices, MODELS, max_tokens=512, max_retries=2)
        self.assertEqual(plan['first_attempts'], 6)
        self.assertEqual(plan['max_calls'], 18)
        worst = sum(Decimal(c['reservation_usd']) for c in plan['calls']) * 3
        self.assertEqual(Decimal(plan['max_exposure_usd']), worst)
        self.assertEqual(set(plan['per_model']), set(MODELS))

    def test_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            provider = LiveLikeProvider({'default': GOOD})
            fixture = load_prices(PRICES)
            live = load_prices(live_prices(tmp), live=True)
            cases = (
                (dict(prices=fixture, run_dir=Path(tmp) / 'a', ceiling=Decimal('5')), 'FIXTURE prices'),
                (dict(prices=live, run_dir=None, ceiling=Decimal('5')), 'needs --run-dir'),
                (dict(prices=live, run_dir=Path(tmp) / 'b', ceiling=None), 'needs a cost ceiling'),
            )
            for kwargs, message in cases:
                with self.subTest(message=message):
                    prices = kwargs.pop('prices')
                    with self.assertRaises(BenchError) as ctx:
                        run_bench(data, manifest, excl, 'pilot', provider, prices, ['fake-economy'], **kwargs)
                    self.assertIn(message, str(ctx.exception))
            with self.assertRaises(BenchError):
                run_bench(data, manifest, excl, 'heldout', provider, live, ['fake-economy'],
                          run_dir=Path(tmp) / 'c', ceiling=Decimal('5'))
            self.assertEqual(provider.calls, 0)

    def test_cli_dry_run_makes_no_calls(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            r = run_module('src.agentroute.bench', '--provider', 'bedrock', '--profile', 'nonexistent-profile',
                           '--region', 'us-east-2', '--split', 'pilot', '--models', 'fake-economy',
                           '--prices', live_prices(tmp), '--ceiling-usd', '5', '--dry-run',
                           '--run-dir', Path(tmp) / 'run', '--data', data, '--splits', manifest,
                           '--exclusions', excl)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('DRY RUN', r.stdout)
            self.assertIn('max exposure', r.stdout)
            self.assertFalse((Path(tmp) / 'run').exists())


if __name__ == '__main__':
    unittest.main()
