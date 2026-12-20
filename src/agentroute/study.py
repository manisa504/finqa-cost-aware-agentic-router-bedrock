"""06 held-out study of the frozen policy: replay on the held-out matrix, a live run, pre-registered gates.

    python -m src.agentroute.study replay --policy policies/05/policy.json --artifact build/04/04.2 \\
        --matrix runs/06-heldout-matrix --out runs/06
    python -m src.agentroute.study live --policy policies/05/policy.json --artifact build/04/04.2 \\
        --prices data/pricing/<snapshot>.json --profile research --region us-east-2 --ceiling-usd 2 \\
        --live-dir runs/06-heldout-live [--dry-run] [--mark-uncertain-as-error]
    python -m src.agentroute.study report --policy policies/05/policy.json --matrix runs/06-heldout-matrix \\
        --replay runs/06/replay.json --live-dir runs/06-heldout-live --out runs/06

Gates (spec 06): G1 cost per success >= 30% lower than premium (paired replay); G2 lower 95% bound of the
accuracy difference > -2 pp (paired company-year bootstrap); G3 live p95 latency <= 1.2x premium's measured p95.
Grading happens only after the router has answered; labels never reach the policy.
"""
import os

os.environ.setdefault('OMP_NUM_THREADS', '1')

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time  # noqa: E402
from decimal import Decimal  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402

from .audit import AuditError  # noqa: E402
from .bench import SEAL_PATH, BenchError, _attempt_cost, _usd, read_seal, reservation  # noqa: E402
from .exclusions import load_split_context  # noqa: E402
from .grader import GRADER_VERSION, AmbiguousLabel, grade, make_gold  # noqa: E402
from .policy import FrozenPolicyError, Policy, load_frozen  # noqa: E402
from .pricing import PricingError, load_prices  # noqa: E402
from .prompt import build_prompt  # noqa: E402
from .replay import ReplayError, _percentile, load_traces, replay  # noqa: E402
from .route import Ledger, Router, Store  # noqa: E402
from .schema import project_request  # noqa: E402
from .selection import SelectError, bootstrap, load_predictor  # noqa: E402

COST_GATE = Decimal('0.30')
ACCURACY_FLOOR = -0.02
LATENCY_RATIO = Decimal('1.2')
SEED = 20261219
RESAMPLES = 2000
DEADLINE_MS = 30_000


class StudyError(Exception):
    pass


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _jsonl(path):
    path = Path(path)
    return [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines() if x.strip()] if path.exists() else []


def _append(path, record):
    with open(path, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(record, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def _require_seal(seal_path, policy):
    """Held-out phases 2 and 3 run only for the policy that unsealed it (spec 06, REVIEW 06 G1)."""
    try:
        if not read_seal(seal_path, policy['sha256']):
            raise StudyError(f'held-out is not unsealed (no seal at {seal_path}); run phase 1 first')
    except BenchError as exc:
        raise StudyError(str(exc)) from None


class _Recorder:
    """Wraps a provider and logs every attempt (model, attempt, error, latency, tokens, cost) before returning."""

    def __init__(self, inner, path, prices, clock):
        self.inner, self.path, self.prices, self.clock = inner, path, prices, clock
        self.name = getattr(inner, 'name', 'unknown')

    def invoke(self, model_id, prompt, *, task_id, attempt):
        t0 = self.clock()
        try:
            response = self.inner.invoke(model_id, prompt, task_id=task_id, attempt=attempt)
        except Exception as exc:
            _append(self.path, {'request_id': task_id, 'model_id': model_id, 'attempt': attempt,
                                'error_type': 'exception', 'exception': type(exc).__name__,
                                'wall_latency_ms': round((self.clock() - t0) * 1000, 1), 'latency_ms': None,
                                'input_tokens': None, 'output_tokens': None, 'stop_reason': None, 'est_usd': None})
            raise
        cost = _attempt_cost(response, self.prices[model_id])
        _append(self.path, {'request_id': task_id, 'model_id': model_id, 'attempt': attempt,
                            'error_type': response.error_type, 'wall_latency_ms': round((self.clock() - t0) * 1000, 1),
                            'latency_ms': response.latency_ms, 'input_tokens': response.input_tokens,
                            'output_tokens': response.output_tokens, 'stop_reason': response.stop_reason,
                            'est_usd': format(cost, 'f') if cost is not None else None})
        return response


def _predictor(policy, artifact):
    if _sha(Path(artifact) / 'manifest.json') != policy['artifact']['manifest_sha256']:
        raise StudyError('the 04 artifact does not match the one recorded in the frozen policy')
    predictor, _, _ = load_predictor(artifact)
    return predictor


# ---------- gates ----------

def _cps(rows):
    correct = sum(r['correct'] for r in rows)
    cost = sum((Decimal(r['cost_usd']) for r in rows), Decimal(0))
    return (cost / correct if correct else None), correct, cost


def _cps_reduction_ci(groups, pol, pro, resamples=RESAMPLES, seed=SEED):
    names = sorted(set(groups))
    index = {g: i for i, g in enumerate(names)}
    k = len(names)
    ca, cb, xa, xb = (np.zeros(k) for _ in range(4))
    for g, a, b in zip(groups, pol, pro):
        i = index[g]
        ca[i] += a['correct']
        cb[i] += b['correct']
        xa[i] += float(a['cost_usd'])
        xb[i] += float(b['cost_usd'])
    draws = np.random.default_rng(seed).integers(0, k, size=(resamples, k))
    sa, sb = ca[draws].sum(1), cb[draws].sum(1)
    ok = (sa > 0) & (sb > 0)
    if not ok.any():
        return None
    red = 1 - (xa[draws].sum(1)[ok] / sa[ok]) / (xb[draws].sum(1)[ok] / sb[ok])
    return [round(float(np.percentile(red, 2.5)), 6), round(float(np.percentile(red, 97.5)), 6)]


def evaluate_gates(policy_rows, pro_rows, live_p95, pro_p95, phases):
    """Mechanical evaluation of the pre-registered gates. Rows: {'group', 'correct', 'cost_usd'} per task (paired)."""
    if len(policy_rows) != len(pro_rows) or not policy_rows:
        raise StudyError('gates need paired, non-empty results')
    pol_cps, pol_correct, pol_cost = _cps(policy_rows)
    pro_cps, pro_correct, pro_cost = _cps(pro_rows)
    reduction = (1 - pol_cps / pro_cps) if pol_cps is not None and pro_cps else None
    groups = [r['group'] for r in policy_rows]
    boot = bootstrap(groups, [r['correct'] for r in policy_rows], [r['correct'] for r in pro_rows],
                     [Decimal(r['cost_usd']) for r in policy_rows], [Decimal(r['cost_usd']) for r in pro_rows],
                     resamples=RESAMPLES, seed=SEED)
    n = len(policy_rows)
    g1 = {'rule': 'cost per success at least 30% lower than premium (point estimate)',
          'policy_cost_per_success': _usd(pol_cps) if pol_cps is not None else None,
          'premium_cost_per_success': _usd(pro_cps) if pro_cps is not None else None,
          'reduction': None if reduction is None else round(float(reduction), 6),
          'reduction_ci': _cps_reduction_ci(groups, policy_rows, pro_rows),
          'pass': reduction is not None and reduction >= COST_GATE}
    g2 = {'rule': 'lower 95% bound of accuracy difference (policy - premium) above -2 pp',
          'policy_accuracy': round(pol_correct / n, 6), 'premium_accuracy': round(pro_correct / n, 6),
          'difference': boot['accuracy_diff'], 'ci': boot['accuracy_diff_ci'],
          'pass': boot['accuracy_diff_ci'][0] > ACCURACY_FLOOR}
    g3 = {'rule': 'live policy p95 latency (measured) <= 1.2 x premium p95 wall latency (measured)',
          'policy_p95_ms': live_p95, 'premium_p95_ms': pro_p95,
          'pass': live_p95 is not None and pro_p95 is not None and Decimal(str(live_p95)) <= LATENCY_RATIO * Decimal(str(pro_p95))}
    gates = {'G1': g1, 'G2': g2, 'G3': g3, 'phases': phases, 'bootstrap': {'resamples': RESAMPLES, 'seed': SEED,
             'groups': boot['groups'], 'cluster': 'company-year'}}
    failed = [k for k in ('G1', 'G2', 'G3') if not gates[k]['pass']]
    incomplete = [k for k, v in phases.items() if v != 'complete']
    gates['failed'] = failed
    gates['verdict'] = 'inconclusive' if incomplete else ('pass' if not failed else 'failed')
    if incomplete:
        gates['inconclusive_because'] = incomplete
    return gates


# ---------- phase 2: replay ----------

def _rows(result):
    return [{'task_id': r['task_id'], 'group': r['group'], 'calls': r['calls'], 'final_model': r['final_model'],
             'status': r['status'], 'correct': r['correct'], 'strict_correct': r['strict_correct'],
             'cost_usd': format(r['cost_usd'], 'f'), 'latency_ms_replayed': r['latency_ms']} for r in result['rows']]


def _summary(result):
    cpc = result['cost_per_correct']
    return {'name': result['name'], 'tasks': result['tasks'], 'correct': result['correct'],
            'accuracy': round(result['accuracy'], 6), 'strict_accuracy': round(result['strict_accuracy'], 6),
            'cost_usd': _usd(result['cost_usd']), 'cost_per_correct': None if cpc is None else _usd(cpc),
            'calls_per_task': round(result['calls_per_task'], 6), 'escalation_rate': round(result['escalation_rate'], 6),
            'low_confidence_rate': round(result['low_confidence_rate'], 6), 'abstain_rate': round(result['abstain_rate'], 6),
            'latency_p95_ms_replayed': result['latency_p95_ms']}


def run_replay(policy_path, artifact, matrix_run, data_dir, splits, out, seal_path=None):
    policy = load_frozen(policy_path)
    _require_seal(seal_path, policy)
    trace, run = load_traces(matrix_run, data_dir, splits, 'heldout', _predictor(policy, artifact), policy['sha256'])
    pol = Policy.from_params(policy['params'])
    results = {'policy': replay(pol, trace), 'premium': replay(Policy('single', pol.models, order=(len(pol.models) - 1,)), trace)}
    singles = {m: _summary(replay(Policy('single', pol.models, order=(i,)), trace)) for i, m in enumerate(pol.models)}
    doc = {'policy_sha256': policy['sha256'], 'policy': policy['name'], 'latency_label': 'replayed',
           'matrix_experiment_id': run['experiment_id'], 'tasks': len(trace),
           'summary': {k: _summary(v) for k, v in results.items()}, 'single_models': singles,
           'rows': {k: _rows(v) for k, v in results.items()}}
    Path(out).mkdir(parents=True, exist_ok=True)
    (Path(out) / 'replay.json').write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


# ---------- phase 3: live ----------

def _heldout_tasks(data_dir, splits, exclusions):
    try:
        raw_manifest, manifest, by_id = load_split_context(data_dir, splits)
    except AuditError as exc:
        raise StudyError(exc.errors[0]) from None
    excluded = {}
    if exclusions is not None:
        doc = json.loads(Path(exclusions).read_bytes())
        if doc.get('split_manifest_sha256') != hashlib.sha256(raw_manifest).hexdigest():
            raise StudyError('grader exclusions were built for a different split manifest')
        excluded = doc['excluded']
    return [(t, by_id[t]) for t in sorted(manifest['splits']['heldout']) if t not in excluded]


def run_live(policy_path, artifact, data_dir, splits, prices_path, live_dir, providers, ceiling,
             deadline_ms=DEADLINE_MS, exclusions=None, mark_uncertain_as_error=False, clock=time.monotonic,
             sleep=time.sleep, seal_path=None):
    """Run the frozen policy on held-out requests, one at a time; resumable; graded after routing."""
    policy = load_frozen(policy_path)
    _require_seal(seal_path, policy)
    pol = Policy.from_params(policy['params'])
    is_live = getattr(providers, 'name', 'fake') != 'fake'
    prices = load_prices(prices_path, live=is_live)
    missing = [m for m in pol.models if m not in prices['models']]
    if missing:
        raise StudyError(f'no price for {", ".join(missing)}')
    predictor = _predictor(policy, artifact)
    tasks = _heldout_tasks(data_dir, splits, exclusions)
    live_dir = Path(live_dir)
    live_dir.mkdir(parents=True, exist_ok=True)
    run_path = live_dir / 'run.json'
    if run_path.exists() and json.loads(run_path.read_text()).get('policy_sha256') != policy['sha256']:
        raise StudyError(f'{live_dir} belongs to a different policy; use a new --live-dir')
    store = Store(live_dir / 'router_results.jsonl')
    done = {r['request_id'] for r in _jsonl(live_dir / 'live.jsonl')}
    intents = {r['request_id'] for r in _jsonl(live_dir / 'intents.jsonl')}
    spent0 = sum((Decimal(r['cost_usd']) for r in store.results().values() if r.get('cost_usd')), Decimal(0))
    spent0 += sum((Decimal(r['charge_usd']) for r in _jsonl(live_dir / 'live.jsonl') if r.get('charge_usd')), Decimal(0))
    ledger = Ledger(Decimal(ceiling) - spent0)
    if isinstance(providers, dict):
        recorded = {m: _Recorder(p, live_dir / 'attempts.jsonl', prices['models'], clock) for m, p in providers.items()}
    else:
        recorded = _Recorder(providers, live_dir / 'attempts.jsonl', prices['models'], clock)
    router = Router(pol, recorded, ledger, store, prices['models'], policy['executor']['p95_latency_ms'], predictor,
                    clock=clock, sleep=sleep)
    status = 'complete'
    for task_id, record in tasks:
        if task_id in done:
            continue
        request = project_request(record)
        if task_id in intents and store.get(task_id) is None:
            if not mark_uncertain_as_error:
                raise StudyError(f'uncertain call: {task_id} started but has no result; it may have been billed. '
                                 'Check, then rerun with --mark-uncertain-as-error')
            worst = max(reservation(build_prompt(request), prices['models'][m], policy['executor']['max_tokens'])
                        for m in pol.models)
            _append(live_dir / 'live.jsonl', {'request_id': task_id, 'status': 'uncertain', 'calls': [],
                                              'cost_usd': None, 'charge_usd': format(worst, 'f'),
                                              'latency_ms_measured': None, 'correct': False, 'strict_correct': False,
                                              'recovered': True})
            continue
        if task_id not in intents:
            _append(live_dir / 'intents.jsonl', {'request_id': task_id})
        recovered = store.get(task_id) is not None
        t0 = clock()
        result = router.answer(task_id, request, deadline_ms)
        latency = None if recovered else round((clock() - t0) * 1000, 1)
        qa = record['qa']
        try:
            gold = make_gold(qa['answer'], qa['exe_ans'])
        except AmbiguousLabel:
            raise StudyError(f'{task_id}: ambiguous label is not excluded') from None
        g = grade(gold, result.get('answer_text')) if result['status'] == 'answered' else None
        _append(live_dir / 'live.jsonl', {
            'request_id': task_id, 'status': result['status'], 'calls': result['calls'],
            'final_model': result.get('final_model'), 'cost_usd': result.get('cost_usd'),
            'low_confidence': result.get('low_confidence'), 'skipped': result.get('skipped'),
            'latency_ms_measured': latency, 'correct': bool(g and g.correct),
            'strict_correct': bool(g and g.strict_correct), 'recovered': recovered})
        if result['status'] == 'budget':
            status = 'budget_stop'
            break
        if result['status'] == 'uncertain':
            status = 'uncertain_stop'
            break
    lines = _jsonl(live_dir / 'live.jsonl')
    spent = sum((Decimal(r['cost_usd'] or r.get('charge_usd') or 0) for r in lines), Decimal(0))
    if status == 'complete' and len({r['request_id'] for r in lines}) < len(tasks):
        status = 'incomplete'
    doc = {'policy_sha256': policy['sha256'], 'policy': policy['name'], 'status': status, 'tasks': len(tasks),
           'completed': len({r['request_id'] for r in lines}), 'ceiling_usd': format(Decimal(ceiling), 'f'),
           'spent_usd': format(spent, 'f'), 'deadline_ms': deadline_ms, 'grader_version': GRADER_VERSION,
           'provider': getattr(providers, 'name', 'unknown'), 'prices_sha256': prices['sha256'],
           'latency_label': 'measured end to end (router call, one request at a time)'}
    run_path.write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return doc


# ---------- report ----------

def _attempt_summary(path):
    """Per-attempt telemetry of the live run (descriptive), or None if the run did not record it."""
    rows = _jsonl(path)
    if not rows:
        return None
    errors = {}
    for r in rows:
        errors[r['error_type'] or 'none'] = errors.get(r['error_type'] or 'none', 0) + 1
    walls = [r['wall_latency_ms'] for r in rows if r.get('wall_latency_ms') is not None]
    return {'attempts': len(rows), 'requests': len({r['request_id'] for r in rows}),
            'retried_requests': len({r['request_id'] for r in rows if r['attempt'] > 1}),
            'error_types': dict(sorted(errors.items())),
            'attempt_wall_p50_ms': _percentile(walls, 0.5), 'attempt_wall_p95_ms': _percentile(walls, 0.95)}


def run_report(policy_path, matrix_run, replay_json, live_dir, out):
    policy = load_frozen(policy_path)
    rep = json.loads(Path(replay_json).read_text())
    if rep['policy_sha256'] != policy['sha256']:
        raise StudyError('replay.json was made with a different policy')
    matrix = json.loads((Path(matrix_run) / 'run.json').read_text())
    if matrix.get('heldout_policy_sha256') != policy['sha256']:
        raise StudyError('the held-out matrix was not unsealed by this policy')
    live = json.loads((Path(live_dir) / 'run.json').read_text())
    if live.get('policy_sha256') != policy['sha256']:
        raise StudyError('the live run used a different policy')
    premium = policy['params']['models'][-1]
    pro_wall = [a['wall_latency_ms'] for a in _jsonl(Path(matrix_run) / 'attempts.jsonl')
                if a['model_id'] == premium and a.get('wall_latency_ms') is not None]
    lines = _jsonl(Path(live_dir) / 'live.jsonl')
    live_lat = [r['latency_ms_measured'] for r in lines if r.get('latency_ms_measured') is not None]
    pro_p95, live_p95 = _percentile(pro_wall, 0.95), _percentile(live_lat, 0.95)
    phases = {'matrix': matrix['status'], 'live': live['status']}
    gates = evaluate_gates(rep['rows']['policy'], rep['rows']['premium'], live_p95, pro_p95, phases)
    live_correct = sum(r['correct'] for r in lines)
    live_cost = sum((Decimal(r['cost_usd'] or r.get('charge_usd') or 0) for r in lines), Decimal(0))
    gates['secondary'] = {
        'live_policy': {'tasks': len(lines), 'correct': live_correct,
                        'accuracy': round(live_correct / len(lines), 6) if lines else None,
                        'strict_accuracy': round(sum(r['strict_correct'] for r in lines) / len(lines), 6) if lines else None,
                        'cost_usd': _usd(live_cost), 'cost_per_success': _usd(live_cost / live_correct) if live_correct else None,
                        'p50_ms_measured': _percentile(live_lat, 0.5), 'p95_ms_measured': live_p95,
                        'statuses': {s: sum(r['status'] == s for r in lines) for s in sorted({r['status'] for r in lines})}},
        'replay_policy': rep['summary']['policy'], 'replay_premium': rep['summary']['premium'],
        'single_models_replayed': rep['single_models'],
        'premium_wall_p50_ms_measured': _percentile(pro_wall, 0.5),
        'live_attempts': _attempt_summary(Path(live_dir) / 'attempts.jsonl')}
    gates['policy'] = {'name': policy['name'], 'sha256': policy['sha256']}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'gates.json').write_text(json.dumps(gates, indent=2, sort_keys=True, default=str) + '\n', encoding='utf-8')
    g1, g2, g3, sec = gates['G1'], gates['G2'], gates['G3'], gates['secondary']

    def yn(x):
        return 'PASS' if x else 'FAIL'
    md = [
        '# 06 held-out study: frozen policy vs premium', '',
        f"Policy **{policy['name']}** (sha {policy['sha256'][:12]}). Held-out tasks: {rep['tasks']}. "
        f"Verdict: **{gates['verdict'].upper()}**" + (f" (failed: {', '.join(gates['failed'])})" if gates['failed'] else ''), '',
        'G1 and G2 use the paired replay of the frozen policy on the held-out matrix (identical responses). '
        'G3 uses measured latencies. Replayed and measured latencies are never mixed.', '',
        '| Gate | Rule | Result | Value | 95% CI |', '|---|---|---|---|---|',
        f"| G1 | {g1['rule']} | {yn(g1['pass'])} | reduction {g1['reduction']} "
        f"(policy ${g1['policy_cost_per_success']} vs premium ${g1['premium_cost_per_success']} per success) | {g1['reduction_ci']} |",
        f"| G2 | {g2['rule']} | {yn(g2['pass'])} | Δ {g2['difference']} "
        f"({g2['policy_accuracy']} vs {g2['premium_accuracy']}) | {g2['ci']} |",
        f"| G3 | {g3['rule']} | {yn(g3['pass'])} | policy p95 {g3['policy_p95_ms']} ms (measured) vs "
        f"premium p95 {g3['premium_p95_ms']} ms (measured) | n/a |", '',
        '## Secondary (descriptive)', '',
        f"- Live policy (measured): accuracy {sec['live_policy']['accuracy']}, cost ${sec['live_policy']['cost_usd']}, "
        f"cost per success ${sec['live_policy']['cost_per_success']}, p50/p95 {sec['live_policy']['p50_ms_measured']}/"
        f"{sec['live_policy']['p95_ms_measured']} ms, statuses {sec['live_policy']['statuses']}.",
        f"- Replayed policy: accuracy {sec['replay_policy']['accuracy']}, cost ${sec['replay_policy']['cost_usd']}, "
        f"escalation {sec['replay_policy']['escalation_rate']}, low-confidence {sec['replay_policy']['low_confidence_rate']}, "
        f"p95 {sec['replay_policy']['latency_p95_ms_replayed']} ms (replayed).",
    ]
    for m, s in sec['single_models_replayed'].items():
        md.append(f"- Single {m} (replayed): accuracy {s['accuracy']}, strict {s['strict_accuracy']}, "
                  f"cost ${s['cost_usd']}, cost per success ${s['cost_per_correct']}.")
    att = sec['live_attempts']
    md.append(f"- Live attempts (measured): {att['attempts']} attempts for {att['requests']} requests, "
              f"{att['retried_requests']} requests retried, error types {att['error_types']}, per-attempt wall "
              f"p50/p95 {att['attempt_wall_p50_ms']}/{att['attempt_wall_p95_ms']} ms." if att else
              '- Live attempts: not recorded (this live run predates per-attempt logging), so retries cannot be '
              'separated from slow single calls.')
    md += ['', f"Phases: {phases}. Accuracy counts every task; failures, abstentions, stops and uncertain calls are incorrect. "
           'Estimated costs only; billing is reconciled separately.']
    (out / 'report.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    return gates


# ---------- CLI ----------

def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.study', description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--policy', type=Path, default=Path('policies/05/policy.json'))
    common.add_argument('--data', type=Path, default=Path('data/finqa'))
    common.add_argument('--splits', type=Path, default=Path('data/splits/split_manifest.json'))
    common.add_argument('--seal', type=Path, default=SEAL_PATH)
    r = sub.add_parser('replay', parents=[common])
    r.add_argument('--artifact', type=Path, required=True)
    r.add_argument('--matrix', type=Path, required=True)
    r.add_argument('--out', type=Path, required=True)
    lv = sub.add_parser('live', parents=[common])
    lv.add_argument('--artifact', type=Path, required=True)
    lv.add_argument('--prices', type=Path, required=True)
    lv.add_argument('--exclusions', type=Path, default=Path('data/grading/grader_exclusions.json'))
    lv.add_argument('--profile', required=True)
    lv.add_argument('--region', required=True)
    lv.add_argument('--ceiling-usd', type=Decimal, required=True)
    lv.add_argument('--live-dir', type=Path, required=True)
    lv.add_argument('--deadline-ms', type=int, default=DEADLINE_MS)
    lv.add_argument('--dry-run', action='store_true')
    lv.add_argument('--mark-uncertain-as-error', action='store_true')
    rp = sub.add_parser('report', parents=[common])
    rp.add_argument('--matrix', type=Path, required=True)
    rp.add_argument('--replay', type=Path, required=True)
    rp.add_argument('--live-dir', type=Path, required=True)
    rp.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd == 'replay':
            doc = run_replay(args.policy, args.artifact, args.matrix, args.data, args.splits, args.out,
                             seal_path=args.seal)
            s = doc['summary']
            print(f"replayed {doc['tasks']} held-out tasks: policy {s['policy']['accuracy']} at ${s['policy']['cost_usd']}; "
                  f"premium {s['premium']['accuracy']} at ${s['premium']['cost_usd']}")
        elif args.cmd == 'live':
            if not (args.ceiling_usd.is_finite() and args.ceiling_usd > 0):
                raise StudyError('--ceiling-usd must be a positive amount')
            if args.dry_run:
                policy = load_frozen(args.policy)
                _require_seal(args.seal, policy)
                prices = load_prices(args.prices, live=True)
                if prices['region'] != args.region:
                    raise StudyError(f'price snapshot is for {prices["region"]}, not {args.region}')
                tasks = _heldout_tasks(args.data, args.splits, args.exclusions)
                models = policy['params']['models']
                worst = sum(max(reservation(build_prompt(project_request(rec)), prices['models'][m], 512) for m in models)
                            for _, rec in tasks)
                print('DRY RUN: no model calls were made.')
                print(f"policy {policy['name']} (sha {policy['sha256'][:12]}), {len(tasks)} held-out requests, "
                      f"profile {args.profile}, region {args.region}, deadline {args.deadline_ms} ms")
                print(f"worst case one call per request at the dearest model ${_usd(worst)}; with 2 retries "
                      f"${_usd(worst * 3)}; ceiling ${_usd(args.ceiling_usd)} (the ledger stops before it)")
                return 0
            from .providers_bedrock import BedrockProvider
            prices = load_prices(args.prices, live=True)
            if prices['region'] != args.region:
                raise StudyError(f'price snapshot is for {prices["region"]}, not {args.region}')
            provider = BedrockProvider.from_profile(args.profile, args.region)
            doc = run_live(args.policy, args.artifact, args.data, args.splits, args.prices, args.live_dir, provider,
                           args.ceiling_usd, args.deadline_ms, args.exclusions, args.mark_uncertain_as_error,
                           seal_path=args.seal)
            print(f"live: status {doc['status']}, {doc['completed']} of {doc['tasks']} requests, spent (est.) ${doc['spent_usd']}")
            return 0 if doc['status'] == 'complete' else 3
        else:
            gates = run_report(args.policy, args.matrix, args.replay, args.live_dir, args.out)
            print(f"verdict {gates['verdict']}; failed {gates['failed']}; wrote {args.out}/report.md")
    except (StudyError, FrozenPolicyError, ReplayError, SelectError, PricingError) as exc:
        print(str(exc)[:300], file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as exc:
        print(f'study: {type(exc).__name__}: {exc}'[:300], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
