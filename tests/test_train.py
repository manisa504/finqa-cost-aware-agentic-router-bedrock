"""04-B dataset guards, 04-C group isolation, 04-E determinism, 04-F parity and manifest. Offline, synthetic."""
import io
import json
import random
import tempfile
import unittest
from pathlib import Path

import joblib
import numpy as np

from _support import make_record, run_module, write_dataset
from src.agentroute.audit import run_audit
from src.agentroute.features import FEATURE_NAMES
from src.agentroute.grader import GRADER_VERSION
from src.agentroute.prompt import PROMPT_VERSION
from src.agentroute.train import (TEST_GRID, TrainError, cv_predict, load_dataset, predict_final,
                                  run_train)

MODELS = ['m-cheap', 'm-mid', 'm-premium']
COST = {'m-cheap': '0.000010', 'm-mid': '0.000020', 'm-premium': '0.000200'}
WORDS = ['What was the percent change in revenue?', 'What is the total of the items?',
         'How much did costs increase from 2008 to 2009?', 'Is the ratio above one?']


def _rec(company, year, n, rng):
    q = WORDS[n % len(WORDS)] + ' ' + ' '.join(str(rng.randint(1, 99)) for _ in range(n % 3))
    rec = make_record(company, year, 1, n, question=q)
    rec['table'] = [['item', '2009', '2008']] + [[f'r{i}', str(rng.randint(1, 900)), str(rng.randint(1, 900))]
                                                for i in range(1 + n % 4)]
    rec['pre_text'] = ['Sentence one. Sentence two.'] * (1 + n % 2)
    return rec


def build_fixture(tmp, seed=3):
    rng = random.Random(seed)
    train = [_rec(f'R{c}', 2011, n, rng) for c in range(40) for n in range(4)]
    dev = [_rec(f'V{c}', 2012, n, rng) for c in range(6) for n in range(3)]
    test = [_rec(f'T{c}', 2013, n, rng) for c in range(8) for n in range(3)]
    private = [make_record('T0', 2013, 1, n, labels=False) for n in range(2)]
    data = write_dataset(Path(tmp) / 'd', {'train.json': train, 'dev.json': dev, 'test.json': test,
                                           'private_test.json': private})
    out = run_audit(data, seed=1, targets={'heldout': 10, 'validation': 10, 'train': 120}, pilot=3)
    splits = Path(tmp) / 'split_manifest.json'
    splits.write_bytes(out['split_manifest.json'])
    manifest = json.loads(out['split_manifest.json'])
    return data, splits, manifest


RUN = {'status': 'complete', 'split': 'train', 'grader_version': GRADER_VERSION, 'prompt_version': PROMPT_VERSION,
       'experiment_id': 'fixture'}


def write_outcomes(tmp, ids, name='tasks.jsonl', drop=None, extra=(), run=None, strip=None):
    """Synthetic outcomes (tasks.jsonl plus its run.json, in their own directory) with some signal."""
    rows = []
    for i, task_id in enumerate(sorted(ids)):
        for m in MODELS:
            if drop == (task_id, m):
                continue
            hard = i % 4 == 0
            correct = {'m-cheap': not hard and i % 3 != 0, 'm-mid': i % 5 != 0, 'm-premium': i % 7 != 0}[m]
            row = {'task_id': task_id, 'model_id': m, 'correct': correct, 'strict_correct': correct,
                   'est_usd': COST[m], 'outcome': 'correct' if correct else 'wrong'}
            if strip and i == 0:
                row.pop(strip)
            rows.append(row)
    rows += list(extra)
    run_dir = Path(tmp) / ('run-' + name.split('.')[0])
    run_dir.mkdir(exist_ok=True)
    (run_dir / 'run.json').write_text(json.dumps(RUN if run is None else run))
    path = run_dir / 'tasks.jsonl'
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))
    return path


class DatasetGuardTests(unittest.TestCase):
    """04-B"""

    def test_dataset_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, splits, man = build_fixture(tmp)
            train = man['splits']['train']
            ds = load_dataset(data, splits, write_outcomes(tmp, train))
            self.assertEqual(len(ds.task_ids), len(train))
            self.assertEqual(ds.models, MODELS)  # ordered by mean cost, cheapest first
            self.assertEqual(ds.X.shape, (len(train), len(FEATURE_NAMES)))
            bad = {
                'missing model': write_outcomes(tmp, train, 'a.jsonl', drop=(sorted(train)[0], 'm-mid')),
                'validation': write_outcomes(tmp, train + man['splits']['validation'][:1], 'b.jsonl'),
                'held-out': write_outcomes(tmp, train + man['splits']['heldout'][:1], 'c.jsonl'),
                'duplicate': write_outcomes(tmp, train, 'd.jsonl', extra=[
                    {'task_id': sorted(train)[0], 'model_id': 'm-mid', 'correct': True, 'strict_correct': True,
                     'est_usd': '0.1', 'outcome': 'correct'}]),
                'no split': write_outcomes(tmp, train + ['ZZZ/2000/page_1.pdf-1'], 'e.jsonl'),
                'no strict_correct': write_outcomes(tmp, train, 'f.jsonl', strip='strict_correct'),
                'other grader': write_outcomes(tmp, train, 'g.jsonl', run=dict(RUN, grader_version='01.0')),
                'other prompt': write_outcomes(tmp, train, 'h.jsonl', run=dict(RUN, prompt_version='v0')),
                'run not complete': write_outcomes(tmp, train, 'i.jsonl', run=dict(RUN, status='budget_stop')),
                'run on validation': write_outcomes(tmp, train, 'j.jsonl', run=dict(RUN, split='validation')),
            }
            for label, path in bad.items():
                with self.subTest(label), self.assertRaises(TrainError):
                    load_dataset(data, splits, path)
            other = Path(tmp) / 'other_manifest.json'
            doc = json.loads(splits.read_text())
            doc['source_sha256']['train.json'] = '0' * 64
            other.write_text(json.dumps(doc))
            with self.assertRaises(TrainError):
                load_dataset(data, other, write_outcomes(tmp, train))
            lone = Path(tmp) / 'lone.jsonl'  # outcomes with no run.json beside them
            lone.write_bytes(write_outcomes(tmp, train, 'k.jsonl').read_bytes())
            with self.assertRaises(TrainError):
                load_dataset(data, splits, lone)




class IsolationTests(unittest.TestCase):
    """04-C"""

    def test_group_isolation(self):
        rng = np.random.default_rng(0)
        n, groups = 200, np.repeat(np.arange(40), 5)
        X = rng.normal(size=(n, 4))
        y = (X[:, 0] + rng.normal(scale=0.5, size=n) > 0).astype(int)
        log = []
        result = cv_predict(X, y, groups, 'logistic', seed=1, grid=TEST_GRID, fit_log=log)
        self.assertEqual(len(result['calibrated']), n)
        self.assertTrue(log)
        for fit_rows, score_rows in log:
            self.assertFalse(set(groups[fit_rows]) & set(groups[score_rows]))
            self.assertFalse(set(fit_rows) & set(score_rows))
        # every row is scored exactly once in the outer loop
        outer = [s for (f, s) in log if len(s) + len(f) == n]
        self.assertEqual(sorted(np.concatenate(outer).tolist()), list(range(n)))
        self.assertTrue(np.all((result['calibrated'] >= 0) & (result['calibrated'] <= 1)))


class TrainRunTests(unittest.TestCase):
    """04-E, 04-F"""

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, splits, man = build_fixture(tmp)
            outcomes = write_outcomes(tmp, man['splits']['train'])
            a = run_train(data, splits, outcomes, grid='test')
            b = run_train(data, splits, outcomes, grid='test')
        for name in ('metrics.json', 'cv_predictions.jsonl', 'manifest.json', 'cost_curve.json',
                     'parity_fixture.json', 'reliability.json'):
            self.assertEqual(a[name], b[name], name)
        metrics = json.loads(a['metrics.json'])
        for m in MODELS:
            self.assertIn('baseline', metrics['models'][m])
            self.assertIn(metrics['models'][m]['selected_learner'], ('logistic', 'boosted'))
            self.assertIn('useful', metrics['models'][m])
            for learner in ('logistic', 'boosted'):  # G3: a verdict for every learner, not only the selected one
                self.assertIn('useful', metrics['models'][m]['learners'][learner])
                self.assertIn('mean_gain', metrics['models'][m]['learners'][learner]['useful_detail'])
            self.assertEqual(set(metrics['models'][m]['ablation']), {'logistic', 'boosted'})
        curve = json.loads(a['cost_curve.json'])
        self.assertEqual(len(curve['threshold_policy']), 21)
        self.assertIn('oracle_cheapest_correct', curve)
        self.assertTrue(any(n.endswith('.svg') for n in a))

    def test_parity_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, splits, man = build_fixture(tmp)
            out = run_train(data, splits, write_outcomes(tmp, man['splits']['train']), grid='test')
        fixture = json.loads(out['parity_fixture.json'])
        self.assertEqual(len(fixture['rows']), 20)
        for m, learners in fixture['expected'].items():
            for learner, want in learners.items():
                model = joblib.load(io.BytesIO(out[f'model_{fixture["slugs"][m]}_{learner}.joblib']))
                got = predict_final(model, np.array([r['features'] for r in fixture['rows']], dtype=float))
                self.assertLessEqual(float(np.max(np.abs(got - np.array(want)))), 1e-9, (m, learner))
        manifest = json.loads(out['manifest.json'])
        for key in ('artifact_version', 'seed', 'python', 'packages', 'feature_schema_sha256',
                    'split_manifest_sha256', 'outcomes_sha256', 'grader_version', 'prompt_version',
                    'learners', 'files'):
            self.assertIn(key, manifest)
        self.assertEqual(manifest['seed'], 20261219)
        self.assertIn('scikit-learn', manifest['packages'])
        self.assertEqual(manifest['outcomes_run']['experiment_id'], 'fixture')  # G1: provenance from run.json

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, splits, man = build_fixture(tmp)
            outcomes = write_outcomes(tmp, man['splits']['train'])
            res = run_module('src.agentroute.train', '--data', data, '--splits', splits, '--outcomes', outcomes,
                             '--out', Path(tmp) / 'out', '--grid', 'test')
            self.assertEqual(res.returncode, 0, res.stderr[-500:])
            self.assertTrue((Path(tmp) / 'out' / 'metrics.json').exists())
            bad = run_module('src.agentroute.train', '--data', data, '--splits', splits, '--outcomes',
                             write_outcomes(tmp, man['splits']['train'] + man['splits']['heldout'][:1], 'h.jsonl'),
                             '--out', Path(tmp) / 'out2', '--grid', 'test')
            self.assertEqual(bad.returncode, 1)
            self.assertFalse((Path(tmp) / 'out2').exists())


if __name__ == '__main__':
    unittest.main()
