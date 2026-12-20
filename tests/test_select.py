"""05-C selection rule, tie-breaks, Pro fallback and deterministic bootstrap."""
import unittest
from decimal import Decimal

from src.agentroute.selection import bootstrap, choose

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


class SelectionGuardTests(unittest.TestCase):
    """REVIEW 05 G3: run_select fails closed on a tampered artifact, parity mismatch, provenance or missing responses."""

    @classmethod
    def setUpClass(cls):
        import hashlib, json, tempfile
        from pathlib import Path
        from src.agentroute.outputs import write_dir
        from src.agentroute.train import run_train
        from test_train import MODELS, build_fixture, write_outcomes
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.data, cls.splits, man = build_fixture(tmp)
        write_dir(tmp / 'artifact', run_train(cls.data, cls.splits, write_outcomes(tmp, man['splits']['train']),
                                              grid='test'))
        cls.artifact = tmp / 'artifact'
        cls.runs = {}
        for split in ('train', 'validation'):
            run_dir = tmp / f'run-{split}'
            run_dir.mkdir()
            tasks, resp = [], []
            for i, t in enumerate(sorted(man['splits'][split])):
                for m in MODELS:
                    ok = (i + MODELS.index(m)) % 2 == 0
                    tasks.append({'task_id': t, 'model_id': m, 'correct': ok, 'strict_correct': ok,
                                  'est_usd': '0.00001', 'latency_ms': 100})
                    resp.append({'task_id': t, 'model_id': m, 'attempt': 1, 'text': '{"answer": 7, "unit": "number"}'})
            (run_dir / 'tasks.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in tasks))
            (run_dir / 'responses.jsonl').write_text(''.join(json.dumps(r) + '\n' for r in resp))
            (run_dir / 'run.json').write_text(json.dumps({
                'status': 'complete', 'split': split, 'grader_version': '02.2', 'prompt_version': 'v1',
                'experiment_id': split, 'models': MODELS}))
            cls.runs[split] = run_dir
        cls.hashlib, cls.json = hashlib, json

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_select(self, artifact=None, train=None, validation=None):
        from src.agentroute.selection import run_select
        return run_select(artifact or self.artifact, train or self.runs['train'],
                          validation or self.runs['validation'], self.data, self.splits)

    def copy(self, path):
        import shutil, tempfile
        from pathlib import Path
        dst = Path(tempfile.mkdtemp(dir=self.tmp.name)) / Path(path).name
        shutil.copytree(path, dst)
        return dst

    def test_baseline_runs(self):
        out = self.run_select()
        self.assertIn('policy.json', out)

    def test_tampered_artifact(self):
        from src.agentroute.selection import SelectError
        art = self.copy(self.artifact)
        (art / 'metrics.json').write_text((art / 'metrics.json').read_text() + ' ')
        with self.assertRaisesRegex(SelectError, 'manifest hash'):
            self.run_select(artifact=art)

    def test_parity_mismatch(self):
        from src.agentroute.selection import SelectError
        art = self.copy(self.artifact)
        parity = self.json.loads((art / 'parity_fixture.json').read_text())
        for learners in parity['expected'].values():
            for values in learners.values():
                values[0] += 0.01
        blob = (self.json.dumps(parity, indent=2, sort_keys=True) + '\n').encode()
        (art / 'parity_fixture.json').write_bytes(blob)
        manifest = self.json.loads((art / 'manifest.json').read_text())
        manifest['files']['parity_fixture.json'] = self.hashlib.sha256(blob).hexdigest()
        (art / 'manifest.json').write_text(self.json.dumps(manifest))
        with self.assertRaisesRegex(SelectError, 'parity'):
            self.run_select(artifact=art)

    def test_provenance_and_missing_response(self):
        from src.agentroute.replay import ReplayError
        run = self.copy(self.runs['validation'])
        doc = self.json.loads((run / 'run.json').read_text())
        (run / 'run.json').write_text(self.json.dumps(dict(doc, grader_version='01.0')))
        with self.assertRaisesRegex(ReplayError, 'grader_version'):
            self.run_select(validation=run)
        run = self.copy(self.runs['validation'])
        lines = (run / 'responses.jsonl').read_text().splitlines()
        (run / 'responses.jsonl').write_text('\n'.join(lines[1:]) + '\n')
        with self.assertRaisesRegex(ReplayError, 'no stored response'):
            self.run_select(validation=run)
