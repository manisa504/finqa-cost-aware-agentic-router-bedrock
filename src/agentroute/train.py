"""Milestone 04: per-model success predictors from pre-call features, with nested group CV and Platt calibration.

    python -m src.agentroute.train --data data/finqa --splits data/splits/split_manifest.json \\
        --outcomes runs/03-dev-train/tasks.jsonl --out build/04/04.2

Train split only. Validation (reserved for 05 policy selection) and held-out (sealed until 06) are refused.
Every reported metric comes from company-year groups unseen by both the model and its calibrator.
"""
import os

os.environ.setdefault('OMP_NUM_THREADS', '1')  # deterministic boosted trees; must precede numpy/sklearn

import argparse  # noqa: E402
import hashlib  # noqa: E402
import importlib.metadata as metadata  # noqa: E402
import inspect  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import math  # noqa: E402
import platform  # noqa: E402
import re  # noqa: E402
import sys  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from decimal import Decimal  # noqa: E402
from pathlib import Path  # noqa: E402

import joblib  # noqa: E402
import numpy as np  # noqa: E402
from sklearn.ensemble import HistGradientBoostingClassifier  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.model_selection import GroupKFold  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402
from threadpoolctl import threadpool_limits  # noqa: E402

from .audit import AuditError, group_key  # noqa: E402
from .exclusions import load_split_context  # noqa: E402
from .features import FEATURE_GROUPS, FEATURE_NAMES, FEATURE_VERSION, extract, schema  # noqa: E402
from .grader import GRADER_VERSION  # noqa: E402
from .metrics import auc, brier, ece, log_loss, reliability, reliability_svg  # noqa: E402
from .outputs import OutputError, write_dir  # noqa: E402
from .prompt import PROMPT_VERSION  # noqa: E402
from .schema import display_id, project_request  # noqa: E402

ARTIFACT_VERSION = '04.2'
SEED = 20261219
OUTER, INNER = 5, 4
LEARNERS = ('logistic', 'boosted')
SEALED = ('validation', 'heldout')
GRIDS = {
    'full': {'logistic': [{'C': 0.1}, {'C': 1.0}, {'C': 10.0}],
             'boosted': [{'max_depth': d, 'max_iter': n} for d in (2, 3) for n in (100, 300)]},
    'test': {'logistic': [{'C': 1.0}], 'boosted': [{'max_depth': 2, 'max_iter': 20}]},  # fast, tests only
}
TEST_GRID = GRIDS['test']
TAUS = [round(i * 0.05, 2) for i in range(21)]
PACKAGES = ('numpy', 'scipy', 'scikit-learn', 'joblib', 'threadpoolctl')
PARITY_ROWS = 20


class TrainError(Exception):
    pass


@dataclass
class Dataset:
    task_ids: list
    groups: np.ndarray
    X: np.ndarray
    y: dict
    strict: dict
    cost: dict
    models: list
    hashes: dict
    run: dict


# ---------- data ----------

def load_dataset(data_dir, splits_path, outcomes_path):
    """Train-split features and per-model labels. Fails closed before any fitting."""
    try:
        raw_manifest, manifest, by_id = load_split_context(data_dir, splits_path)
    except AuditError as exc:
        raise TrainError(exc.errors[0]) from None
    raw_outcomes = Path(outcomes_path).read_bytes()
    run = _outcomes_run(outcomes_path)
    train = set(manifest['splits']['train'])
    sealed = {i for s in SEALED for i in manifest['splits'][s]}
    table = {}
    for n, line in enumerate(raw_outcomes.decode('utf-8').splitlines(), 1):
        if not line.strip():
            continue
        row = json.loads(line)
        task_id, model = row.get('task_id'), row.get('model_id')
        if not isinstance(task_id, str) or not isinstance(model, str):
            raise TrainError(f'outcomes line {n}: task_id and model_id must be strings')
        if task_id in sealed:
            raise TrainError(f'{display_id(task_id)}: validation/held-out outcomes are refused in 04')
        if task_id not in train:
            raise TrainError(f'{display_id(task_id)}: not in the train split')
        if (task_id, model) in table:
            raise TrainError(f'{display_id(task_id)} {model}: duplicate outcome')
        if not isinstance(row.get('correct'), bool) or not isinstance(row.get('strict_correct'), bool) \
                or row.get('est_usd') is None:
            raise TrainError(f'{display_id(task_id)} {model}: needs boolean correct, strict_correct and est_usd')
        table[(task_id, model)] = row
    if not table:
        raise TrainError('outcomes: no rows')
    task_ids = sorted({t for t, _ in table})
    models = sorted({m for _, m in table})
    for t in task_ids:
        for m in models:
            if (t, m) not in table:
                raise TrainError(f'{display_id(t)}: missing outcome for {m}')
    cost = {m: [Decimal(table[(t, m)]['est_usd']) for t in task_ids] for m in models}
    models.sort(key=lambda m: (sum(cost[m]) / len(task_ids), m))  # cheapest first
    X = np.array([[float(v) for v in extract(project_request(by_id[t])).values()] for t in task_ids])
    groups = np.array([group_key(by_id[t]['filename']) for t in task_ids])
    if any(g is None for g in groups):
        raise TrainError('a train record has no company-year group')
    return Dataset(
        task_ids=task_ids, groups=groups, X=X,
        y={m: np.array([int(table[(t, m)]['correct']) for t in task_ids]) for m in models},
        strict={m: np.array([int(table[(t, m)]['strict_correct']) for t in task_ids]) for m in models},
        cost=cost, models=models, run=run,
        hashes={'split_manifest': hashlib.sha256(raw_manifest).hexdigest(),
                'outcomes': hashlib.sha256(raw_outcomes).hexdigest()})


def _outcomes_run(outcomes_path):
    """The 03 run.json beside tasks.jsonl must show a complete train run made with this grader and prompt."""
    path = Path(outcomes_path).parent / 'run.json'
    if not path.exists():
        raise TrainError(f'outcomes: no run.json beside {Path(outcomes_path).name}; provenance unknown')
    run = json.loads(path.read_bytes())
    want = {'status': 'complete', 'split': 'train', 'grader_version': GRADER_VERSION, 'prompt_version': PROMPT_VERSION}
    for key, value in want.items():
        if run.get(key) != value:
            raise TrainError(f'outcomes run.json: {key} is {run.get(key)!r}, expected {value!r}')
    return {k: run.get(k) for k in (*want, 'experiment_id')}


# ---------- learners ----------

def _logistic(C):
    """L2 logistic regression with inverse strength C (scikit-learn >= 1.10 spells it alpha = 1/C)."""
    if 'alpha' in inspect.signature(LogisticRegression).parameters:
        return LogisticRegression(alpha=1.0 / C, max_iter=5000)
    return LogisticRegression(C=C, max_iter=5000)


def _estimator(learner, params, seed):
    if learner == 'logistic':
        return Pipeline([('scale', StandardScaler()), ('clf', _logistic(params['C']))])
    return HistGradientBoostingClassifier(max_depth=params['max_depth'], max_iter=params['max_iter'],
                                          learning_rate=0.05, min_samples_leaf=20, early_stopping=False,
                                          random_state=seed)


def _fit(learner, params, seed, X, y):
    if len(np.unique(y)) < 2:  # one class in this fold: predict its rate
        return ('constant', float(y.mean()))
    return ('model', _estimator(learner, params, seed).fit(X, y))


def _proba(fitted, X):
    kind, obj = fitted
    return np.full(len(X), obj) if kind == 'constant' else obj.predict_proba(X)[:, 1]


def _logit(p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p))


def _fit_platt(raw, y):
    if len(np.unique(y)) < 2:
        return ('identity', 1.0, 0.0)
    lr = _logistic(1e6).fit(_logit(raw).reshape(-1, 1), y)
    return ('platt', float(lr.coef_[0][0]), float(lr.intercept_[0]))


def _calibrate(calib, raw):
    kind, a, b = calib
    if kind == 'identity':
        return np.asarray(raw, dtype=float)
    return 1 / (1 + np.exp(-(a * _logit(raw) + b)))


def _select_and_calibrate(X, y, groups, learner, seed, grid, inner, fit_log, idx):
    """Inner group CV: pick hyperparameters by Brier; fit Platt on the chosen setting's out-of-fold scores."""
    splits = list(GroupKFold(n_splits=inner).split(X, y, groups))
    best = None
    for params in grid[learner]:
        oof = np.zeros(len(y))
        for a, b in splits:
            oof[b] = _proba(_fit(learner, params, seed, X[a], y[a]), X[b])
            if fit_log is not None:
                fit_log.append((idx[a], idx[b]))
        score = brier(oof.tolist(), y.tolist())
        if best is None or score < best[0]:
            best = (score, params, oof)
    return best[1], _fit_platt(best[2], y)


def cv_predict(X, y, groups, learner, seed=SEED, grid=GRIDS['full'], fit_log=None, outer=OUTER, inner=INNER):
    """Outer group CV with nested selection and calibration. Returns out-of-fold predictions for every row."""
    n = len(y)
    raw, cal, base = np.zeros(n), np.zeros(n), np.zeros(n)
    fold = np.zeros(n, dtype=int)
    chosen = []
    for k, (tr, te) in enumerate(GroupKFold(n_splits=outer).split(X, y, groups)):
        params, calib = _select_and_calibrate(X[tr], y[tr], groups[tr], learner, seed, grid, inner, fit_log, tr)
        fitted = _fit(learner, params, seed, X[tr], y[tr])
        if fit_log is not None:
            fit_log.append((tr, te))
        raw[te] = _proba(fitted, X[te])
        cal[te] = _calibrate(calib, raw[te])
        base[te] = y[tr].mean()
        fold[te] = k
        chosen.append(params)
    return {'raw': raw, 'calibrated': cal, 'baseline': base, 'fold': fold, 'chosen': chosen}


def fit_final(X, y, groups, learner, seed=SEED, grid=GRIDS['full'], inner=INNER):
    params, calib = _select_and_calibrate(X, y, groups, learner, seed, grid, inner, None, np.arange(len(y)))
    return {'learner': learner, 'params': params, 'fitted': _fit(learner, params, seed, X, y), 'calib': calib,
            'feature_names': list(FEATURE_NAMES), 'feature_version': FEATURE_VERSION}


def predict_final(final, X):
    return _calibrate(final['calib'], _proba(final['fitted'], X))


# ---------- reporting ----------

def _r(x, digits=10):
    return None if x is None else round(float(x), digits)


def _scores(p, y):
    p, y = list(map(float, p)), list(map(int, y))
    return {'brier': _r(brier(p, y)), 'log_loss': _r(log_loss(p, y)), 'auc': _r(auc(p, y)), 'ece': _r(ece(p, y))}


def _fold_briers(p, y, fold):
    return [brier(p[fold == k].tolist(), y[fold == k].tolist()) for k in sorted(set(fold.tolist()))]


def _mean_se(values):
    m = sum(values) / len(values)
    if len(values) < 2:
        return m, 0.0
    var = sum((v - m) ** 2 for v in values) / (len(values) - 1)
    return m, math.sqrt(var / len(values))


def _verdict(res, y):
    gains = [b - s for b, s in zip(_fold_briers(res['baseline'], y, res['fold']),
                                   _fold_briers(res['calibrated'], y, res['fold']))]
    gain, se = _mean_se(gains)
    return {'useful': bool(gain > se),
            'useful_detail': {'rule': 'mean fold Brier gain over base rate > 1 SE', 'mean_gain': _r(gain), 'se': _r(se)}}


def _slug(model):
    return re.sub(r'[^A-Za-z0-9]+', '-', model).strip('-')


def _usd(value):
    return format(value.quantize(Decimal('0.000000000001')), 'f')


def _policy_summary(choice, ds):
    """choice[i] = index into ds.models (or a list of indices tried, for cascades)."""
    n = len(ds.task_ids)
    cost, correct, share = Decimal(0), 0, [0] * len(ds.models)
    for i, c in enumerate(choice):
        tried = c if isinstance(c, list) else [c]
        cost += sum((ds.cost[ds.models[j]][i] for j in tried), Decimal(0))
        correct += int(ds.y[ds.models[tried[-1]]][i])
        share[tried[-1]] += 1
    return {'accuracy': _r(correct / n), 'correct': correct, 'cost_usd': _usd(cost),
            'cost_per_correct': _usd(cost / correct) if correct else None,
            'final_model_share': {m: _r(s / n, 4) for m, s in zip(ds.models, share)}}


def _cost_curve(ds, selected_p):
    n, k = len(ds.task_ids), len(ds.models)
    curve = {'note': ('Descriptive, train out-of-fold predictions and actual 03 costs. No threshold is chosen in 04. '
                      'Entries marked uses_labels are bounds that a real policy cannot reach.'),
             'models_by_cost': ds.models,
             'single_model': {m: _policy_summary([j] * n, ds) for j, m in enumerate(ds.models)},
             'threshold_policy': []}
    for tau in TAUS:
        choice = [next((j for j in range(k) if selected_p[ds.models[j]][i] >= tau), k - 1) for i in range(n)]
        curve['threshold_policy'].append(dict(_policy_summary(choice, ds), tau=tau))
    oracle = [next((j for j in range(k) if ds.y[ds.models[j]][i]), 0) for i in range(n)]
    cascade = [list(range(next((j for j in range(k) if ds.y[ds.models[j]][i]), k - 1) + 1)) for i in range(n)]
    curve['oracle_cheapest_correct'] = dict(_policy_summary(oracle, ds), uses_labels=True)
    curve['cascade_perfect_validator'] = dict(_policy_summary(cascade, ds), uses_labels=True)
    return curve


def _dump_model(final):
    buf = io.BytesIO()
    joblib.dump(final, buf)
    return buf.getvalue()


def _json(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + '\n').encode('utf-8')


def run_train(data_dir, splits_path, outcomes_path, grid='full', seed=SEED, outer=OUTER, inner=INNER):
    """Pure training run: returns {file name: bytes}. Raises TrainError."""
    ds = load_dataset(data_dir, splits_path, outcomes_path)
    if len(set(ds.groups.tolist())) < outer:
        raise TrainError(f'need at least {outer} company-year groups, found {len(set(ds.groups.tolist()))}')
    g = GRIDS[grid]
    files, metrics, rel, cv_rows, selected_p, finals = {}, {}, {}, [], {}, {}
    with threadpool_limits(1):
        for m in ds.models:
            y = ds.y[m]
            entry = {'base_rate': _r(y.mean()), 'strict_rate': _r(ds.strict[m].mean()), 'learners': {},
                     'ablation': {}}
            results = {}
            for learner in LEARNERS:
                res = cv_predict(ds.X, y, ds.groups, learner, seed, g, None, outer, inner)
                results[learner] = res
                mean, se = _mean_se(_fold_briers(res['calibrated'], y, res['fold']))
                entry['learners'][learner] = {
                    'raw': _scores(res['raw'], y), 'calibrated': _scores(res['calibrated'], y),
                    'brier_fold_mean': _r(mean), 'brier_fold_se': _r(se), 'chosen_params': res['chosen'],
                    **_verdict(res, y)}
                entry['ablation'][learner] = {}
                for group, names in FEATURE_GROUPS.items():
                    cols = [i for i, n in enumerate(FEATURE_NAMES) if n not in names]
                    ab = cv_predict(ds.X[:, cols], y, ds.groups, learner, seed, g, None, outer, inner)
                    entry['ablation'][learner][group] = _r(
                        brier(ab['calibrated'].tolist(), y.tolist()) - brier(res['calibrated'].tolist(), y.tolist()))
                for i, t in enumerate(ds.task_ids):
                    cv_rows.append({'task_id': t, 'model_id': m, 'learner': learner, 'fold': int(res['fold'][i]),
                                    'raw': _r(res['raw'][i], 12), 'calibrated': _r(res['calibrated'][i], 12),
                                    'baseline': _r(res['baseline'][i], 12), 'label': int(y[i])})
                finals[(m, learner)] = fit_final(ds.X, y, ds.groups, learner, seed, g, inner)
            entry['baseline'] = _scores(results[LEARNERS[0]]['baseline'], y)
            selected = min(LEARNERS, key=lambda name: (entry['learners'][name]['calibrated']['brier'], name))
            entry.update(selected_learner=selected, useful=entry['learners'][selected]['useful'],
                         useful_detail=entry['learners'][selected]['useful_detail'],
                         selection_note=('selected on the same outer folds as the verdict (best of 2); '
                                         'see each learner\'s own verdict'))
            metrics[m] = entry
            selected_p[m] = results[selected]['calibrated']
            rel[m] = {learner: reliability(results[learner]['calibrated'].tolist(), y.tolist()) for learner in LEARNERS}
            for b in (x for bins in rel[m].values() for x in bins):
                b['mean_p'], b['observed'] = _r(b['mean_p']), _r(b['observed'])
            files[f'reliability_{_slug(m)}.svg'] = reliability_svg(
                rel[m][selected], f'{m} ({selected}, out-of-fold, calibrated)').encode('utf-8')

    files['metrics.json'] = _json({'artifact_version': ARTIFACT_VERSION, 'n_tasks': len(ds.task_ids),
                                   'n_groups': len(set(ds.groups.tolist())), 'models': metrics,
                                   'note': 'All scores are out-of-fold over company-year groups (nested CV).'})
    files['reliability.json'] = _json(rel)
    files['cv_predictions.jsonl'] = ''.join(json.dumps(r, sort_keys=True) + '\n' for r in cv_rows).encode('utf-8')
    files['cost_curve.json'] = _json(_cost_curve(ds, selected_p))
    files['feature_schema.json'] = _json(schema())
    header = 'task_id,group,' + ','.join(FEATURE_NAMES) + '\n'
    files['features_train.csv'] = (header + ''.join(
        f'{t},{g_},' + ','.join(repr(float(v)) for v in row) + '\n'
        for t, g_, row in zip(ds.task_ids, ds.groups, ds.X))).encode('utf-8')
    parity = list(range(min(PARITY_ROWS, len(ds.task_ids))))
    files['parity_fixture.json'] = _json({
        'rows': [{'task_id': ds.task_ids[i], 'features': [float(v) for v in ds.X[i]]} for i in parity],
        'slugs': {m: _slug(m) for m in ds.models},
        'expected': {m: {learner: [float(v) for v in predict_final(finals[(m, learner)], ds.X[parity])]
                         for learner in LEARNERS} for m in ds.models}})
    for (m, learner), final in finals.items():
        files[f'model_{_slug(m)}_{learner}.joblib'] = _dump_model(final)
    files['manifest.json'] = _json({
        'artifact_version': ARTIFACT_VERSION, 'seed': seed, 'python': platform.python_version(),
        'packages': {p: metadata.version(p) for p in PACKAGES},
        'feature_version': FEATURE_VERSION, 'feature_schema_sha256': schema()['sha256'],
        'split_manifest_sha256': ds.hashes['split_manifest'], 'outcomes_sha256': ds.hashes['outcomes'],
        'outcomes_run': ds.run,
        'grader_version': GRADER_VERSION, 'prompt_version': PROMPT_VERSION, 'models_by_cost': ds.models,
        'learners': {'grid': grid, 'grids': g, 'outer_folds': outer, 'inner_folds': inner,
                     'cv': 'GroupKFold by company-year', 'calibration': 'platt (sigmoid) on inner out-of-fold'},
        'files': {name: hashlib.sha256(blob).hexdigest() for name, blob in sorted(files.items())}})
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.train', description=__doc__.splitlines()[0])
    parser.add_argument('--data', type=Path, default=Path('data/finqa'))
    parser.add_argument('--splits', type=Path, default=Path('data/splits/split_manifest.json'))
    parser.add_argument('--outcomes', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--grid', choices=sorted(GRIDS), default='full', help='"test" is a tiny grid for tests only')
    args = parser.parse_args(argv)
    try:
        files = run_train(args.data, args.splits, args.outcomes, grid=args.grid)
        write_dir(args.out, files)
    except (TrainError, OutputError) as exc:
        print(str(exc)[:300], file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as exc:
        print(f'train: {type(exc).__name__}: {exc}'[:300], file=sys.stderr)
        return 1
    metrics = json.loads(files['metrics.json'])
    print(f'wrote {args.out}: {metrics["n_tasks"]} tasks, {metrics["n_groups"]} groups')
    for m, e in metrics['models'].items():
        s = e['learners'][e['selected_learner']]['calibrated']
        print(f'  {m}: base rate {e["base_rate"]:.3f}, {e["selected_learner"]} Brier {s["brier"]:.4f} '
              f'vs baseline {e["baseline"]["brier"]:.4f}, AUC {s["auc"]}, useful={e["useful"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
