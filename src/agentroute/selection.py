"""Select and freeze the routing policy on validation (05). No model calls; replays 03 traces.

    python -m src.agentroute.selection --artifact build/04/04.2 --out policies/05

Eligible: validation accuracy >= single(premium) accuracy - margin (default 1 pp).
Chosen: lowest cost per correct; ties -> fewer calls per task, simpler family, name.
A paired company-year bootstrap of the accuracy difference and cost ratio vs premium is reported for every candidate.
"""
import os

os.environ.setdefault('OMP_NUM_THREADS', '1')

import argparse  # noqa: E402
import hashlib  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
from collections import defaultdict  # noqa: E402
from decimal import Decimal  # noqa: E402
from pathlib import Path  # noqa: E402

import joblib  # noqa: E402
import numpy as np  # noqa: E402

from .features import FEATURE_VERSION, extract  # noqa: E402
from .outputs import OutputError, write_dir  # noqa: E402
from .policy import FAMILIES, POLICY_VERSION, candidates  # noqa: E402
from .replay import ReplayError, _percentile, load_traces, replay  # noqa: E402
from .train import predict_final  # noqa: E402
from .validator import VALIDATOR_VERSION, candidates as op_candidates, context_numbers, verdict  # noqa: E402

SEED = 20261219
RESAMPLES = 2000
MARGIN = 0.01


class SelectError(Exception):
    pass


def _r(x, digits=10):
    return None if x is None else round(float(x), digits)


def _usd(x):
    return None if x is None else format(Decimal(x).quantize(Decimal('0.000000000001')), 'f')


def choose(table, pro_name, margin=MARGIN):
    """(chosen, eligible) under the 05 rule."""
    pro = next(c for c in table if c['name'] == pro_name)
    floor = pro['accuracy'] - margin - 1e-12
    eligible = [c for c in table if c['accuracy'] >= floor]

    def key(c):
        cpc = c['cost_per_correct']
        return (float('inf') if cpc is None else cpc, c['calls_per_task'],
                FAMILIES.index(c['family']) if c['family'] in FAMILIES else len(FAMILIES), c['name'])
    return (min(eligible, key=key) if eligible else pro), eligible


def bootstrap(groups, policy_correct, pro_correct, policy_cost, pro_cost, resamples=RESAMPLES, seed=SEED):
    """Paired cluster bootstrap over company-year groups: accuracy difference and cost ratio vs premium."""
    names = sorted(set(groups))
    index = {g: i for i, g in enumerate(names)}
    k = len(names)
    n, a, b, ca, cb = (np.zeros(k) for _ in range(5))
    for g, pa, pb, xa, xb in zip(groups, policy_correct, pro_correct, policy_cost, pro_cost):
        i = index[g]
        n[i] += 1
        a[i] += pa
        b[i] += pb
        ca[i] += float(xa)
        cb[i] += float(xb)
    rng = np.random.default_rng(seed)
    draws = rng.integers(0, k, size=(resamples, k))
    tasks = n[draws].sum(axis=1)
    diff = (a[draws].sum(axis=1) - b[draws].sum(axis=1)) / tasks
    ratio = ca[draws].sum(axis=1) / cb[draws].sum(axis=1)
    return {'accuracy_diff': _r((a.sum() - b.sum()) / n.sum()),
            'accuracy_diff_ci': [_r(np.percentile(diff, 2.5)), _r(np.percentile(diff, 97.5))],
            'cost_ratio': _r(ca.sum() / cb.sum()),
            'cost_ratio_ci': [_r(np.percentile(ratio, 2.5)), _r(np.percentile(ratio, 97.5))],
            'resamples': resamples, 'seed': seed, 'groups': k}


def load_predictor(artifact_dir):
    """Selected 04 learner per model, after checking file hashes and the parity fixture."""
    artifact_dir = Path(artifact_dir)
    manifest = json.loads((artifact_dir / 'manifest.json').read_bytes())
    for name, sha in manifest['files'].items():
        if hashlib.sha256((artifact_dir / name).read_bytes()).hexdigest() != sha:
            raise SelectError(f'artifact file {name} does not match its manifest hash')
    if manifest['feature_version'] != FEATURE_VERSION:
        raise SelectError('artifact feature version differs from this code')
    metrics = json.loads((artifact_dir / 'metrics.json').read_bytes())
    parity = json.loads((artifact_dir / 'parity_fixture.json').read_bytes())
    finals, selected = {}, {}
    for model in manifest['models_by_cost']:
        learner = metrics['models'][model]['selected_learner']
        name = f'model_{parity["slugs"][model]}_{learner}.joblib'
        finals[model] = joblib.load(io.BytesIO((artifact_dir / name).read_bytes()))  # our own file, hash-checked
        got = predict_final(finals[model], np.array([r['features'] for r in parity['rows']], dtype=float))
        if float(np.max(np.abs(got - np.array(parity['expected'][model][learner])))) > 1e-9:
            raise SelectError(f'{model}: parity fixture mismatch')
        selected[model] = {'learner': learner, 'file': name, 'sha256': manifest['files'][name]}

    def predictor(request):
        x = np.array([[float(v) for v in extract(request).values()]])
        return {m: float(predict_final(f, x)[0]) for m, f in finals.items()}
    return predictor, manifest, selected


def validator_stats(trace, models):
    """How often v1 accepts correct vs wrong train responses (labels describe the validator, never feed it)."""
    out = {m: defaultdict(lambda: defaultdict(int)) for m in models}
    for task in trace:
        cands = op_candidates(context_numbers(task['request']))
        for m in models:
            v = verdict(task['request'], task['models'][m]['text'], cands)
            label = 'correct' if task['models'][m]['correct'] else 'wrong'
            for key in ('accepted', 'support', 'unit_cue', 'schema'):
                out[m][label][f'{key}={v[key]}'] += 1
            out[m][label]['n'] += 1
    return {m: {lab: dict(sorted(c.items())) for lab, c in d.items()} for m, d in out.items()}


def _summary(result, boot):
    return {'name': result['name'], 'family': result['family'], 'params': result['params'],
            'tasks': result['tasks'], 'correct': result['correct'], 'accuracy': _r(result['accuracy']),
            'strict_accuracy': _r(result['strict_accuracy']), 'cost_usd': _usd(result['cost_usd']),
            'cost_per_correct': _usd(result['cost_per_correct']), 'calls_per_task': _r(result['calls_per_task']),
            'escalation_rate': _r(result['escalation_rate']), 'low_confidence_rate': _r(result['low_confidence_rate']),
            'abstain_rate': _r(result['abstain_rate']), 'latency_p50_ms_replayed': result['latency_p50_ms'],
            'latency_p95_ms_replayed': result['latency_p95_ms'], 'vs_premium': boot}


def _json(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + '\n').encode('utf-8')


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_select(artifact, train_run, validation_run, data_dir, splits, margin=MARGIN):
    predictor, manifest, selected = load_predictor(artifact)
    models = tuple(manifest['models_by_cost'])
    if manifest['split_manifest_sha256'] != _sha(splits):
        raise SelectError('artifact was trained on a different split manifest')
    train, train_run_doc = load_traces(train_run, data_dir, splits, 'train')
    val, val_run_doc = load_traces(validation_run, data_dir, splits, 'validation', predictor)
    if set(train_run_doc['models']) != set(models) or set(val_run_doc['models']) != set(models):
        raise SelectError('03 runs and the 04 artifact cover different models')
    pro_name = f'single({models[-1]})'
    results = {p.name: replay(p, val) for p in candidates(models)}
    pro = results[pro_name]
    groups = [r['group'] for r in pro['rows']]
    table = []
    for name, res in results.items():
        boot = bootstrap(groups, [r['correct'] for r in res['rows']], [r['correct'] for r in pro['rows']],
                         [r['cost_usd'] for r in res['rows']], [r['cost_usd'] for r in pro['rows']])
        table.append(dict(_summary(res, boot), _raw=res))
    for c in table:  # selection works on exact values
        c['_cpc'] = c['_raw']['cost_per_correct']
    chosen, eligible = choose([{'name': c['name'], 'family': c['family'], 'accuracy': c['_raw']['accuracy'],
                                'cost_per_correct': c['_cpc'], 'calls_per_task': c['_raw']['calls_per_task']}
                               for c in table], pro_name, margin)
    chosen_row = next(c for c in table if c['name'] == chosen['name'])
    p95 = {m: _percentile([t['models'][m]['latency_ms'] or 0 for t in train], 0.95) for m in models}
    public = [{k: v for k, v in c.items() if not k.startswith('_')} for c in table]
    public.sort(key=lambda c: (Decimal(c['cost_per_correct']) if c['cost_per_correct'] else Decimal('Infinity'),
                               c['name']))
    body = {
        'policy_version': POLICY_VERSION, 'name': chosen_row['name'], 'params': chosen_row['params'],
        'validator_version': VALIDATOR_VERSION, 'feature_version': FEATURE_VERSION,
        'artifact': {'version': manifest['artifact_version'], 'manifest_sha256': _sha(Path(artifact) / 'manifest.json'),
                     'selected': selected},
        'split_manifest_sha256': _sha(splits),
        'runs': {'train': {'experiment_id': train_run_doc['experiment_id'],
                           'tasks_sha256': _sha(Path(train_run) / 'tasks.jsonl')},
                 'validation': {'experiment_id': val_run_doc['experiment_id'],
                                'tasks_sha256': _sha(Path(validation_run) / 'tasks.jsonl')}},
        'selection': {'rule': 'eligible if validation accuracy >= premium accuracy - margin; '
                              'min cost per correct; ties: fewer calls, simpler family, name',
                      'margin': margin, 'baseline': pro_name, 'baseline_accuracy': _r(pro['accuracy']),
                      'baseline_cost_usd': _usd(pro['cost_usd']), 'eligible': sorted(c['name'] for c in eligible),
                      'candidates': len(table)},
        'validation_result': {k: v for k, v in chosen_row.items() if not k.startswith('_')},
        'executor': {'p95_latency_ms': p95, 'max_tokens': 512, 'max_retries': 2,
                     'note': 'p95 from train provider latencies; replayed, not measured end to end'},
    }
    body['sha256'] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    lines = ['# 05 policy comparison (validation, replayed 03 traces)', '',
             f'Baseline {pro_name}: accuracy {pro["accuracy"]:.4f}, cost ${_usd(pro["cost_usd"])}. '
             f'Eligible if accuracy >= baseline - {margin:.2f}. Chosen: **{chosen_row["name"]}**.', '',
             'Latency is the replayed sum of 03 provider latencies (pairs in parallel), not measured end to end.', '',
             '| Policy | Accuracy | Δ vs premium (95% CI) | Cost | Cost ratio (95% CI) | Cost/correct | Calls/task | Escalation | p95 ms |',
             '|---|---|---|---|---|---|---|---|---|']
    for c in public:
        v = c['vs_premium']
        lines.append(f"| {c['name']} | {c['accuracy']:.4f} | {v['accuracy_diff']:+.4f} "
                     f"[{v['accuracy_diff_ci'][0]:+.3f}, {v['accuracy_diff_ci'][1]:+.3f}] | ${Decimal(c['cost_usd']):.4f} | "
                     f"{v['cost_ratio']:.3f} [{v['cost_ratio_ci'][0]:.3f}, {v['cost_ratio_ci'][1]:.3f}] | "
                     f"${Decimal(c['cost_per_correct']):.6f} | {c['calls_per_task']:.2f} | {c['escalation_rate']:.3f} | "
                     f"{c['latency_p95_ms_replayed']} |")
    return {'policy.json': _json(body), 'comparison.json': _json(public),
            'comparison.md': ('\n'.join(lines) + '\n').encode('utf-8'),
            'validator_train.json': _json(validator_stats(train, models))}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.selection', description=__doc__.splitlines()[0])
    parser.add_argument('--artifact', type=Path, required=True)
    parser.add_argument('--train-run', type=Path, default=Path('runs/03-dev-train'))
    parser.add_argument('--validation-run', type=Path, default=Path('runs/03-dev-validation'))
    parser.add_argument('--data', type=Path, default=Path('data/finqa'))
    parser.add_argument('--splits', type=Path, default=Path('data/splits/split_manifest.json'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        files = run_select(args.artifact, args.train_run, args.validation_run, args.data, args.splits)
        write_dir(args.out, files)
    except (SelectError, ReplayError, OutputError) as exc:
        print(str(exc)[:300], file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as exc:
        print(f'select: {type(exc).__name__}: {exc}'[:300], file=sys.stderr)
        return 1
    policy = json.loads(files['policy.json'])
    r = policy['validation_result']
    print(f"wrote {args.out}: chosen {policy['name']} | accuracy {r['accuracy']:.4f} "
          f"(Δ {r['vs_premium']['accuracy_diff']:+.4f}) | cost ratio {r['vs_premium']['cost_ratio']:.3f} | "
          f"eligible {len(policy['selection']['eligible'])} of {policy['selection']['candidates']}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
