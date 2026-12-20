"""Offline replay of a policy on stored 03 traces: no model calls, actual 03 costs and provider latencies.

Labels are attached to the trace only to score the policy's final answer; the policy never sees them.
"""
import json
from decimal import Decimal
from pathlib import Path

from .audit import AuditError, group_key
from .exclusions import load_split_context
from .grader import GRADER_VERSION
from .prompt import PROMPT_VERSION
from .schema import project_request


class ReplayError(Exception):
    pass


def _percentile(values, q):
    if not values:
        return None
    s = sorted(values)
    k = max(0, min(len(s) - 1, int(round(q * (len(s) - 1)))))
    return s[k]


def replay(policy, trace):
    rows = []
    for task in trace:
        decision = policy.run(task['request'], task['p'], lambda m, t=task: t['models'][m]['text'])
        called = [task['models'][m] for m in decision.calls]
        if policy.family == 'agree':  # the pair runs in parallel, a fallback call after it
            lat = [c['latency_ms'] or 0 for c in called]
            latency = max(lat[:2]) + sum(lat[2:])
        else:
            latency = sum(c['latency_ms'] or 0 for c in called)
        final = task['models'][decision.final_model] if decision.final_model else None
        rows.append({'task_id': task['task_id'], 'group': task['group'], 'calls': decision.calls,
                     'final_model': decision.final_model, 'status': decision.status,
                     'low_confidence': decision.low_confidence,
                     'correct': bool(final and final['correct'] and decision.status == 'answered'),
                     'strict_correct': bool(final and final['strict_correct'] and decision.status == 'answered'),
                     'cost_usd': sum((c['cost'] for c in called), Decimal(0)), 'latency_ms': latency})
    n = len(rows)
    correct = sum(r['correct'] for r in rows)
    cost = sum((r['cost_usd'] for r in rows), Decimal(0))
    first = 2 if policy.family == 'agree' else 1
    lat = [r['latency_ms'] for r in rows]
    return {'name': policy.name, 'family': policy.family, 'params': policy.params(), 'rows': rows, 'tasks': n,
            'correct': correct, 'accuracy': correct / n if n else None,
            'strict_accuracy': sum(r['strict_correct'] for r in rows) / n if n else None,
            'cost_usd': cost, 'cost_per_correct': cost / correct if correct else None,
            'calls_per_task': sum(len(r['calls']) for r in rows) / n if n else None,
            'escalation_rate': sum(len(r['calls']) > first for r in rows) / n if n else None,
            'low_confidence_rate': sum(r['low_confidence'] for r in rows) / n if n else None,
            'abstain_rate': sum(r['status'] == 'abstained' for r in rows) / n if n else None,
            'latency_p50_ms': _percentile(lat, 0.5), 'latency_p95_ms': _percentile(lat, 0.95)}


def load_traces(run_dir, data_dir, splits_path, split, predictor=None, heldout_policy_sha=None):
    """Tasks of one 03/06 run with request, group, final response text per model, cost, latency and labels.

    Held-out traces load only for the frozen policy that unsealed them (06)."""
    run_dir = Path(run_dir)
    run = json.loads((run_dir / 'run.json').read_bytes())
    want = {'status': 'complete', 'split': split, 'grader_version': GRADER_VERSION, 'prompt_version': PROMPT_VERSION}
    for key, value in want.items():
        if run.get(key) != value:
            raise ReplayError(f'{run_dir}/run.json: {key} is {run.get(key)!r}, expected {value!r}')
    if split == 'heldout' and (heldout_policy_sha is None or run.get('heldout_policy_sha256') != heldout_policy_sha):
        raise ReplayError('held-out traces load only with the frozen policy that unsealed them')
    try:
        _, manifest, by_id = load_split_context(data_dir, splits_path)
    except AuditError as exc:
        raise ReplayError(exc.errors[0]) from None
    in_split = set(manifest['splits'][split])
    responses = {}
    for line in (run_dir / 'responses.jsonl').read_text(encoding='utf-8').splitlines():
        r = json.loads(line)
        key = (r['task_id'], r['model_id'])
        if key not in responses or r['attempt'] > responses[key][0]:
            responses[key] = (r['attempt'], r['text'])
    tasks = {}
    for line in (run_dir / 'tasks.jsonl').read_text(encoding='utf-8').splitlines():
        t = json.loads(line)
        if t['task_id'] not in in_split:
            raise ReplayError(f'{t["task_id"]}: not in the {split} split')
        if (t['task_id'], t['model_id']) not in responses:
            raise ReplayError(f'{t["task_id"]} {t["model_id"]}: no stored response')
        tasks.setdefault(t['task_id'], {})[t['model_id']] = {
            'text': responses[(t['task_id'], t['model_id'])][1], 'correct': bool(t['correct']),
            'strict_correct': bool(t['strict_correct']), 'cost': Decimal(t['est_usd']),
            'latency_ms': t['latency_ms']}
    models = set(run['models'])
    trace = []
    for task_id in sorted(tasks):
        if set(tasks[task_id]) != models:
            raise ReplayError(f'{task_id}: missing a model outcome')
        request = project_request(by_id[task_id])
        trace.append({'task_id': task_id, 'group': group_key(by_id[task_id]['filename']), 'request': request,
                      'p': predictor(request) if predictor else {}, 'models': tasks[task_id]})
    return trace, run
