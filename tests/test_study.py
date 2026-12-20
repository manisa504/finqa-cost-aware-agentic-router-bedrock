"""06-A unseal guard, 06-B gate evaluation, 06-C replay/live/report pipeline. Offline, fake providers."""
import hashlib
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from _support import ROOT
from src.agentroute.bench import BenchError, plan_run, run_bench
from src.agentroute.features import FEATURE_VERSION
from src.agentroute.outputs import write_dir
from src.agentroute.policy import POLICY_VERSION, FrozenPolicyError, load_frozen
from src.agentroute.pricing import load_prices
from src.agentroute.providers import FakeProvider
from src.agentroute.study import evaluate_gates, run_live, run_replay, run_report
from src.agentroute.validator import VALIDATOR_VERSION

GOOD = {'text': '{"answer": 7, "unit": "number"}', 'input_tokens': 1000, 'output_tokens': 20,
        'latency_ms': 100, 'wall_latency_ms': 120, 'stop_reason': 'end_turn', 'error_type': None}


def freeze(path, models, artifact_sha='0' * 64, tau=0.75, split_manifest=None, **overrides):
    body = {'split_manifest_sha256': hashlib.sha256(Path(split_manifest).read_bytes()).hexdigest()
            if split_manifest else None,
            'policy_version': POLICY_VERSION, 'validator_version': VALIDATOR_VERSION,
            'feature_version': FEATURE_VERSION, 'name': f'learned({tau:.2f})',
            'params': {'family': 'learned', 'models': list(models), 'order': [], 'tau': tau, 'pair': [],
                       'fallback': []},
            'artifact': {'version': '04.2', 'manifest_sha256': artifact_sha},
            'executor': {'p95_latency_ms': {m: 100 for m in models}, 'max_tokens': 512, 'max_retries': 2}}
    body.update(overrides)
    body['sha256'] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    Path(path).write_text(json.dumps(body))
    return Path(path)


def prices_file(tmp, models):
    doc = {'label': 'FIXTURE study prices', 'currency': 'USD',
           'models': {m: {'input_per_million': str(0.1 * (i + 1) ** 2), 'output_per_million': str(0.4 * (i + 1) ** 2)}
                      for i, m in enumerate(models)}}
    path = Path(tmp) / 'prices.json'
    path.write_text(json.dumps(doc))
    return path


class UnsealTests(unittest.TestCase):
    """06-A"""

    def test_unseal_guard(self):
        from test_bench import setup_data
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, _ = setup_data(tmp)
            models = ['fake-economy', 'fake-premium']
            prices = load_prices(ROOT / 'fixtures' / 'prices_fixture.json')
            seal = Path(tmp) / 'seal.json'
            run = lambda **kw: run_bench(data, manifest, excl, 'heldout', FakeProvider({'default': GOOD}),
                                         prices, models, **{'seal_path': seal, **kw})
            with self.assertRaisesRegex(BenchError, 'sealed'):
                run()
            good = freeze(Path(tmp) / 'p.json', models, split_manifest=manifest)
            tampered = Path(tmp) / 't.json'
            doc = json.loads(good.read_text())
            doc['params']['tau'] = 0.5
            tampered.write_text(json.dumps(doc))
            with self.assertRaises(FrozenPolicyError):
                load_frozen(tampered)
            with self.assertRaises(FrozenPolicyError):
                load_frozen(freeze(Path(tmp) / 'v.json', models, validator_version='v0'))
            with self.assertRaisesRegex(BenchError, 'models'):
                run(unseal_policy=load_frozen(freeze(Path(tmp) / 'm.json', ['fake-economy', 'other'],
                                                     split_manifest=manifest)))
            out = run(unseal_policy=load_frozen(good), run_dir=Path(tmp) / 'r')
            policy_sha = json.loads(good.read_text())['sha256']
            self.assertEqual(json.loads(out['run.json'])['heldout_policy_sha256'], policy_sha)
            header = json.loads((Path(tmp) / 'r' / 'journal.jsonl').read_text().splitlines()[0])
            self.assertEqual(header['heldout_policy_sha256'], policy_sha)
            self.assertIn('unsealed_at', header)
            self.assertEqual(json.loads(seal.read_text())['policy_sha256'], policy_sha)

    def test_seal_pins_one_policy(self):
        """06-A (REVIEW 06 G1): after unsealing, held-out refuses any other policy sha."""
        from test_bench import setup_data
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, _ = setup_data(tmp)
            models = ['fake-economy', 'fake-premium']
            prices = load_prices(ROOT / 'fixtures' / 'prices_fixture.json')
            seal = Path(tmp) / 'seal.json'
            first = load_frozen(freeze(Path(tmp) / 'a.json', models, split_manifest=manifest))
            other = load_frozen(freeze(Path(tmp) / 'b.json', models, tau=0.5, split_manifest=manifest))
            run = lambda pol, d, **kw: run_bench(data, manifest, excl, 'heldout', FakeProvider({'default': GOOD}),
                                                 prices, models, run_dir=Path(tmp) / d, unseal_policy=pol, **kw)
            with self.assertRaisesRegex(BenchError, 'seal'):
                run(first, 'r0')                                       # no seal path given
            plan_run(data, manifest, excl, 'heldout', prices, models, unseal_policy=first, seal_path=seal)
            self.assertFalse(seal.exists())                            # a dry run does not unseal
            run(first, 'r1', seal_path=seal)
            run(first, 'r1', seal_path=seal)                           # resume of the same policy is allowed
            for call in (lambda: run(other, 'r2', seal_path=seal),
                         lambda: plan_run(data, manifest, excl, 'heldout', prices, models, unseal_policy=other,
                                          seal_path=seal)):
                with self.assertRaisesRegex(BenchError, 'already unsealed'):
                    call()

    def test_unseal_checks_pipeline_versions(self):
        """06-A (REVIEW 06 G3): artifact version and split manifest must match."""
        from test_bench import setup_data
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, _ = setup_data(tmp)
            models = ['fake-economy', 'fake-premium']
            with self.assertRaisesRegex(FrozenPolicyError, 'artifact'):
                load_frozen(freeze(Path(tmp) / 'a.json', models, split_manifest=manifest,
                                   artifact={'version': '04.1', 'manifest_sha256': '0' * 64}))
            wrong = Path(tmp) / 'other_manifest.json'
            wrong.write_text('{}')
            with self.assertRaisesRegex(BenchError, 'split manifest'):
                plan_run(data, manifest, excl, 'heldout', load_prices(ROOT / 'fixtures' / 'prices_fixture.json'),
                         models, unseal_policy=load_frozen(freeze(Path(tmp) / 'w.json', models, split_manifest=wrong)),
                         seal_path=Path(tmp) / 'seal.json')


def rows(n, correct, cost, group_size=5):
    return [{'group': f'G{i // group_size}', 'correct': bool(correct(i)), 'cost_usd': Decimal(cost)} for i in range(n)]


class GateTests(unittest.TestCase):
    """06-B"""

    def gates(self, pol, pro, live_p95=100, pro_p95=100, phases=None):
        return evaluate_gates(pol, pro, live_p95, pro_p95, phases or {'matrix': 'complete', 'live': 'complete'})

    def test_pass_and_boundaries(self):
        pro = rows(200, lambda i: True, '0.010')
        pol = rows(200, lambda i: True, '0.007')                    # exactly 30% cheaper per success
        g = self.gates(pol, pro, live_p95=120, pro_p95=100)         # exactly 1.2x
        self.assertEqual((g['G1']['pass'], g['G2']['pass'], g['G3']['pass'], g['verdict']), (True, True, True, 'pass'))
        g = self.gates(rows(200, lambda i: True, '0.00701'), pro)
        self.assertFalse(g['G1']['pass'])
        self.assertEqual(g['verdict'], 'failed')
        self.assertIn('G1', g['failed'])
        self.assertFalse(self.gates(pol, pro, live_p95=121, pro_p95=100)['G3']['pass'])

    def test_accuracy_bound(self):
        pro = rows(400, lambda i: True, '0.01')
        worse = rows(400, lambda i: i % 10 != 0, '0.001')            # -10 pp
        g = self.gates(worse, pro)
        self.assertFalse(g['G2']['pass'])
        self.assertLess(g['G2']['ci'][0], -0.02)

    def test_undefined_and_inconclusive(self):
        pro = rows(50, lambda i: False, '0.01')
        g = self.gates(rows(50, lambda i: False, '0.001'), pro)
        self.assertIsNone(g['G1']['policy_cost_per_success'])
        self.assertFalse(g['G1']['pass'])
        g = self.gates(rows(50, lambda i: True, '0.001'), rows(50, lambda i: True, '0.01'),
                       phases={'matrix': 'complete', 'live': 'budget_stop'})
        self.assertEqual(g['verdict'], 'inconclusive')


class PipelineTests(unittest.TestCase):
    """06-C: matrix (fake) -> replay -> live (fake, resumable) -> report."""

    def test_pipeline(self):
        from test_train import MODELS, build_fixture, write_outcomes
        from src.agentroute.audit import run_audit  # noqa: F401  (fixture builder uses it)
        from src.agentroute.exclusions import run_exclusions
        from src.agentroute.train import run_train
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            data, splits, man = build_fixture(tmp)
            excl = tmp / 'excl.json'
            excl.write_bytes(run_exclusions(data, splits)['grader_exclusions.json'])
            write_dir(tmp / 'artifact', run_train(data, splits, write_outcomes(tmp, man['splits']['train']),
                                                  grid='test'))
            art_sha = hashlib.sha256((tmp / 'artifact' / 'manifest.json').read_bytes()).hexdigest()
            policy = freeze(tmp / 'policy.json', MODELS, artifact_sha=art_sha, tau=0.5, split_manifest=splits)
            seal = tmp / 'seal.json'
            prices = prices_file(tmp, MODELS)
            matrix = tmp / 'matrix'
            run_bench(data, splits, excl, 'heldout', FakeProvider({'default': GOOD}), load_prices(prices), MODELS,
                      run_dir=matrix, unseal_policy=load_frozen(policy), seal_path=seal)
            out = tmp / 'study'
            replay_doc = run_replay(policy, tmp / 'artifact', matrix, data, splits, out, seal_path=seal)
            self.assertEqual(replay_doc['latency_label'], 'replayed')
            provider = FakeProvider({'default': GOOD})
            live_dir = tmp / 'live'
            live = run_live(policy, tmp / 'artifact', data, splits, prices, live_dir, provider,
                            ceiling=Decimal('1'), deadline_ms=30_000, seal_path=seal)
            n = len(man['splits']['heldout'])
            self.assertEqual((live['status'], live['completed']), ('complete', n))
            calls = provider.calls
            again = run_live(policy, tmp / 'artifact', data, splits, prices, live_dir, provider,
                             ceiling=Decimal('1'), deadline_ms=30_000, seal_path=seal)
            self.assertEqual(provider.calls, calls)                    # resume: nothing re-called
            self.assertEqual(again['completed'], n)
            routed = [json.loads(x) for x in (live_dir / 'router_results.jsonl').read_text().splitlines()]
            self.assertFalse(any('correct' in r for r in routed))     # grading happens after routing
            attempts = [json.loads(x) for x in (live_dir / 'attempts.jsonl').read_text().splitlines()]
            self.assertEqual(len(attempts), calls)                     # REVIEW 06 G2: every call is logged
            for key in ('request_id', 'model_id', 'attempt', 'error_type', 'wall_latency_ms', 'latency_ms',
                        'input_tokens', 'output_tokens', 'est_usd'):
                self.assertIn(key, attempts[0])
            from src.agentroute.study import StudyError
            other = freeze(tmp / 'other.json', MODELS, artifact_sha=art_sha, tau=0.6, split_manifest=splits)
            with self.assertRaisesRegex(StudyError, 'seal'):
                run_live(other, tmp / 'artifact', data, splits, prices, tmp / 'live2', provider,
                         ceiling=Decimal('1'), deadline_ms=30_000, seal_path=seal)
            with self.assertRaisesRegex(StudyError, 'seal'):
                run_replay(other, tmp / 'artifact', matrix, data, splits, tmp / 'o2', seal_path=seal)
            gates = run_report(policy, matrix, out / 'replay.json', live_dir, out)
            self.assertIn(gates['verdict'], ('pass', 'failed', 'inconclusive'))
            report = (out / 'report.md').read_text()
            self.assertIn('live_attempts', gates['secondary'])
            for word in ('G1', 'G2', 'G3', 'replayed', 'measured', 'attempts'):
                self.assertIn(word, report)
            # a dangling intent (a crash mid-call) blocks resume until marked
            with open(live_dir / 'live.jsonl', encoding='utf-8') as fh:
                lines = fh.read().splitlines()
            (live_dir / 'live.jsonl').write_text('\n'.join(lines[:-1]) + '\n')
            results = (live_dir / 'router_results.jsonl').read_text().splitlines()
            (live_dir / 'router_results.jsonl').write_text('\n'.join(results[:-1]) + '\n')
            with self.assertRaisesRegex(StudyError, 'uncertain'):
                run_live(policy, tmp / 'artifact', data, splits, prices, live_dir, provider,
                         ceiling=Decimal('1'), deadline_ms=30_000, seal_path=seal)


if __name__ == '__main__':
    unittest.main()
