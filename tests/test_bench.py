"""02-D attempt/task rows, retries, usage and malformed responses; 02-E CLI guards."""
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from _support import ROOT, SMALL_PILOT, run_module, split_fixture, write_dataset
from src.agentroute.audit import run_audit
from src.agentroute.bench import BenchError, load_prices, run_bench
from src.agentroute.exclusions import run_exclusions
from src.agentroute.providers import FakeProvider

PRICES = ROOT / 'fixtures' / 'prices_fixture.json'
GOOD = {'text': '{"answer": 7, "unit": "number"}', 'input_tokens': 1000, 'output_tokens': 50,
        'latency_ms': 100, 'stop_reason': 'end_turn', 'error_type': None}
THROTTLED = {'text': None, 'input_tokens': 0, 'output_tokens': 0, 'latency_ms': 20,
             'stop_reason': None, 'error_type': 'throttled'}


def setup_data(tmp):
    data = write_dataset(Path(tmp) / 'd', split_fixture())
    out = run_audit(data, seed=1, targets={'heldout': 5, 'validation': 5, 'train': 10}, pilot=SMALL_PILOT)
    splits = Path(tmp) / 'splits'
    splits.mkdir()
    (splits / 'split_manifest.json').write_bytes(out['split_manifest.json'])
    grading = Path(tmp) / 'grading'
    grading.mkdir()
    excl = run_exclusions(data, splits / 'split_manifest.json')['grader_exclusions.json']
    (grading / 'grader_exclusions.json').write_bytes(excl)
    pilot = json.loads(out['split_manifest.json'])['splits']['pilot']
    return data, splits / 'split_manifest.json', grading / 'grader_exclusions.json', pilot


def rows(blob):
    return [json.loads(x) for x in blob.decode('utf-8').splitlines()]


class BenchTests(unittest.TestCase):

    def run_pilot(self, script, models=('fake-economy', 'fake-premium'), tmp=None):
        data, manifest, excl, pilot = setup_data(tmp)
        provider = FakeProvider(script)
        out = run_bench(data, manifest, excl, 'pilot', provider, load_prices(PRICES), list(models))
        return out, pilot, provider

    def test_rows_and_totals(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            script = {'default': GOOD, 'responses': [
                dict(GOOD, task_id=pilot[0], model_id='fake-premium', attempt=1,
                     text='{"answer": 9, "unit": "number"}')]}
            out = run_bench(data, manifest, excl, 'pilot', FakeProvider(script),
                            load_prices(PRICES), ['fake-economy', 'fake-premium'])
            again = run_bench(data, manifest, excl, 'pilot', FakeProvider(script),
                              load_prices(PRICES), ['fake-economy', 'fake-premium'])
        self.assertEqual(out, again)
        attempts, tasks, run = rows(out['attempts.jsonl']), rows(out['tasks.jsonl']), json.loads(out['run.json'])
        self.assertEqual(len(attempts), 3 * 2)
        self.assertEqual(len(tasks), 3 * 2)
        for task in tasks:
            mine = [a for a in attempts if (a['task_id'], a['model_id']) == (task['task_id'], task['model_id'])]
            self.assertEqual(task['attempts'], len(mine))
            self.assertEqual(Decimal(task['est_usd']), sum(Decimal(a['est_usd']) for a in mine))
            self.assertEqual(task['input_tokens'], sum(a['input_tokens'] for a in mine))
        econ = run['models']['fake-economy']
        prem = run['models']['fake-premium']
        self.assertEqual((econ['correct'], econ['tasks']), (3, 3))
        self.assertEqual(prem['correct'], 2)
        self.assertEqual(Decimal(econ['est_usd_total']), Decimal('0.00036'))  # 3 x (1000*0.10 + 50*0.40)/1e6
        self.assertEqual(Decimal(econ['cost_per_correct']), Decimal('0.00012'))
        self.assertEqual(econ['format_compliance'], '1.0000')
        self.assertTrue(all(a['prompt_version'] == 'v1' and len(a['prompt_sha256']) == 64 for a in attempts))
        self.assertTrue(run['prices_label'].startswith('FIXTURE'))
        self.assertEqual(len({a['experiment_id'] for a in attempts}), 1)

    def test_retry_usage_malformed(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            a, b, c = pilot
            script = {'default': GOOD, 'responses': [
                dict(THROTTLED, task_id=a, model_id='fake-economy', attempt=1),
                dict(THROTTLED, task_id=b, model_id='fake-economy', attempt=1),
                dict(THROTTLED, task_id=b, model_id='fake-economy', attempt=2),
                dict(THROTTLED, task_id=b, model_id='fake-economy', attempt=3),
                dict(GOOD, task_id=c, model_id='fake-economy', attempt=1, text='garbage reply'),
                dict(GOOD, task_id=c, model_id='fake-premium', attempt=1, input_tokens=None),
            ]}
            provider = FakeProvider(script)
            out = run_bench(data, manifest, excl, 'pilot', provider, load_prices(PRICES),
                            ['fake-economy', 'fake-premium'])
        attempts, tasks = rows(out['attempts.jsonl']), rows(out['tasks.jsonl'])
        task = {(t['task_id'], t['model_id']): t for t in tasks}
        self.assertEqual(task[(a, 'fake-economy')]['attempts'], 2)
        self.assertTrue(task[(a, 'fake-economy')]['correct'])
        self.assertEqual(task[(b, 'fake-economy')]['attempts'], 3)          # 1 call + 2 retries, no 4th
        self.assertEqual(task[(b, 'fake-economy')]['outcome'], 'error')
        self.assertEqual(task[(c, 'fake-economy')]['attempts'], 1)          # malformed is not retried
        self.assertEqual(task[(c, 'fake-economy')]['outcome'], 'invalid')
        missing = task[(c, 'fake-premium')]
        self.assertIsNone(missing['est_usd'])
        self.assertFalse(missing['usage_complete'])
        self.assertEqual(provider.calls, 9)
        throttled = [x for x in attempts if x['error_type'] == 'throttled']
        self.assertEqual(len(throttled), 4)
        self.assertTrue(all(x['est_usd'] is not None for x in throttled))  # costed, at $0 usage
        run = json.loads(out['run.json'])
        self.assertIsNone(run['models']['fake-premium']['est_usd_total'])
        self.assertIsNone(run['models']['fake-premium']['cost_per_correct'])
        self.assertEqual(run['models']['fake-premium']['usage_incomplete_tasks'], 1)

    def test_cli_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            provider = FakeProvider({'default': GOOD})
            for split, models, message in (('pilot', ['fake-economy', 'nope'], 'unknown model or missing price: nope'),
                                           ('heldout', ['fake-economy'], 'heldout: sealed; unseal only with the frozen policy')):
                with self.subTest(split=split):
                    with self.assertRaises(BenchError) as ctx:
                        run_bench(data, manifest, excl, split, provider, load_prices(PRICES), models)
                    self.assertIn(message, str(ctx.exception))
            self.assertEqual(provider.calls, 0)
            script = Path(tmp) / 'script.json'
            script.write_text(json.dumps({'default': GOOD}))
            out = Path(tmp) / 'bench'
            common = ('--data', data, '--splits', manifest, '--exclusions', excl, '--script', script,
                      '--prices', PRICES, '--out', out)
            bad = run_module('src.agentroute.bench', '--split', 'pilot', '--models', 'nope', *common)
            self.assertEqual(bad.returncode, 1)
            self.assertIn('unknown model or missing price: nope', bad.stderr)
            self.assertFalse(out.exists())
            ok = run_module('src.agentroute.bench', '--split', 'pilot', '--models', 'fake-economy', *common)
            self.assertEqual(ok.returncode, 0, ok.stderr)
            self.assertEqual(sorted(p.name for p in out.iterdir()), ['attempts.jsonl', 'run.json', 'tasks.jsonl'])

    def test_prescribed_abstention_is_compliant(self):
        """The prompt's own abstain format counts as compliant; a bare-text abstain does not."""
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            script = {'default': dict(GOOD, text='{"answer": null, "unit": "none"}'), 'responses': [
                dict(GOOD, task_id=pilot[0], model_id='fake-economy', attempt=1, text='ABSTAIN')]}
            out = run_bench(data, manifest, excl, 'pilot', FakeProvider(script),
                            load_prices(PRICES), ['fake-economy'])
        summary = json.loads(out['run.json'])['models']['fake-economy']
        self.assertEqual(summary['outcomes'], {'abstain': 3})
        self.assertEqual(summary['format_compliance'], '0.6667')

    def test_experiment_id_tracks_provider_config(self):
        """REVIEW 02 G3: different scripts give different experiment IDs; the same script, the same ID."""
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            wrong = dict(GOOD, text='{"answer": 9, "unit": "number"}')
            ids = [json.loads(run_bench(data, manifest, excl, 'pilot', FakeProvider({'default': s}),
                                        load_prices(PRICES), ['fake-economy'])['run.json'])['experiment_id']
                   for s in (GOOD, wrong, GOOD)]
        self.assertNotEqual(ids[0], ids[1])
        self.assertEqual(ids[0], ids[2])

    def test_provider_exception_is_logged_not_fatal(self):
        """REVIEW 02 G4 (partial): an exception becomes an unretried 'exception' error row."""
        class Flaky(FakeProvider):
            def invoke(self, model_id, prompt, *, task_id, attempt):
                if self.calls == 1:
                    self.calls += 1
                    raise ConnectionError('socket closed')
                return super().invoke(model_id, prompt, task_id=task_id, attempt=attempt)

        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            provider = Flaky({'default': GOOD})
            out = run_bench(data, manifest, excl, 'pilot', provider, load_prices(PRICES), ['fake-economy'])
        tasks = rows(out['tasks.jsonl'])
        attempts = rows(out['attempts.jsonl'])
        self.assertEqual(len(tasks), 3)
        failed = [a for a in attempts if a['error_type'] == 'exception']
        self.assertEqual(len(failed), 1)
        self.assertIsNone(failed[0]['est_usd'])
        task = next(t for t in tasks if t['task_id'] == failed[0]['task_id'])
        self.assertEqual((task['attempts'], task['outcome'], task['usage_complete']), (1, 'error', False))
        self.assertEqual(provider.calls, 3)

    def test_stale_exclusions_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, pilot = setup_data(tmp)
            manifest.write_bytes(manifest.read_bytes() + b' ')
            with self.assertRaises(BenchError) as ctx:
                run_bench(data, manifest, excl, 'pilot', FakeProvider({'default': GOOD}),
                          load_prices(PRICES), ['fake-economy'])
        self.assertIn('built for a different split manifest', str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
