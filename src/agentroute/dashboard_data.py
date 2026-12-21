"""08: dashboard data from committed, measured run files only. Every section says where it came from and what kind
of number it is (measured, replayed or estimated). A missing file gives "not available", never a zero.

    python -m src.agentroute.dashboard_data --out runs/08        (writes dashboard.json and summary.html)
"""
import argparse
import html
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

MATRIX_RUNS = ('03-dev-train', '03-dev-validation', '06-heldout-matrix')
TASK_FIELDS = ('task_id', 'model_id', 'outcome', 'correct', 'strict_correct', 'est_usd', 'wall_latency_ms')
LIVE_FIELDS = ('request_id', 'status', 'final_model', 'correct', 'cost_usd', 'latency_ms_measured')
SMALL_N = 20
SLOW_MS = 2000  # live requests above this form the slow latency group
NOT_EXECUTED = [
    ('Claude Haiku/Sonnet 5.5 on Bedrock', 'AccessDenied for this account; AWS case 179780868900005 open'),
    ('SageMaker reproduction (04 phase L)', 'deferred; needs separate approval'),
    ('Production deployment', 'blocked: the 06 held-out verdict failed (G1, G3)'),
    ('SEC or other non-FinQA evaluation', 'out of scope; would be a separate study'),
    ('Billing reconciliation (03, 06, 07)', 'pending: usage matches logs; billed cost not yet posted'),
]


class DataError(Exception):
    pass


def _jsonl(path):
    rows = []
    for i, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except ValueError:
                raise DataError(f'{Path(path).parent.name}/{Path(path).name}: line {i} is not valid JSON') from None
    return rows


def _section(value, source, kind, note=''):
    return {'value': value, 'source': source, 'kind': kind, 'note': note}


def _na(source, kind):
    return _section(None, source, kind, f'not available ({source})')


def _pct(values, q):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[min(len(values) - 1, int(q * len(values)))]


def _need(row, fields, where):
    missing = [f for f in fields if f not in row]
    if missing:
        raise DataError(f'{where}: row lacks {missing}')


def load_tasks(root):
    rows, sources = [], []
    for name in MATRIX_RUNS:
        run_dir = Path(root) / 'runs' / name
        if not (run_dir / 'tasks.jsonl').exists():
            continue
        run = json.loads((run_dir / 'run.json').read_text())
        raw = _jsonl(run_dir / 'tasks.jsonl')
        models = {r.get('model_id') for r in raw}
        if len(raw) != run['tasks_completed'] * len(models):
            raise DataError(f'{name}: {len(raw)} task rows, run.json says {run["tasks_completed"]} x {len(models)}')
        for r in raw:
            _need(r, TASK_FIELDS, name)
            rows.append({'split': run['split'], 'task_id': r['task_id'], 'model': r['model_id'],
                         'outcome': r['outcome'], 'correct': bool(r['correct']),
                         'strict_correct': bool(r['strict_correct']), 'cost_usd': r['est_usd'],
                         'latency_ms': r['wall_latency_ms'], 'declared_unit': r.get('declared_unit'),
                         'company_year': r['task_id'].rsplit('/', 1)[0]})
        sources.append(f'runs/{name}/tasks.jsonl')
    if not rows:
        return _na('runs/03-dev-*/tasks.jsonl, runs/06-heldout-matrix/tasks.jsonl', 'measured')
    return _section(rows, ', '.join(sources), 'measured',
                    'one row per task and model; latency is measured wall time; cost is estimated from tokens')


def model_summary(tasks):
    groups = defaultdict(list)
    for r in tasks:
        groups[(r['split'], r['model'])].append(r)
    out = []
    for (split, model), rs in sorted(groups.items()):
        correct = sum(r['correct'] for r in rs)
        cost = sum((Decimal(r['cost_usd']) for r in rs), Decimal(0))
        out.append({'split': split, 'model': model, 'n': len(rs), 'correct': correct,
                    'accuracy': round(correct / len(rs), 6), 'strict_accuracy': round(sum(r['strict_correct'] for r in rs) / len(rs), 6),
                    'cost_usd': format(cost, 'f'), 'cost_per_correct': format(cost / correct, '.9f') if correct else None,
                    'latency_p50_ms': _pct([r['latency_ms'] for r in rs], 0.5),
                    'latency_p95_ms': _pct([r['latency_ms'] for r in rs], 0.95)})
    return out


def _gap(lat):
    """Median of the slow group minus median of the rest (ms), or None if either group is empty."""
    slow = [x for x in lat if x is not None and x > SLOW_MS]
    rest = [x for x in lat if x is not None and x <= SLOW_MS]
    return round(_pct(slow, 0.5) - _pct(rest, 0.5), 1) if slow and rest else None


def load_live(root):
    path = Path(root) / 'runs' / '06-heldout-live' / 'live.jsonl'
    if not path.exists():
        return _na('runs/06-heldout-live/live.jsonl', 'measured')
    rows = _jsonl(path)
    for r in rows:
        _need(r, LIVE_FIELDS, 'runs/06-heldout-live/live.jsonl')
    lat = [r['latency_ms_measured'] for r in rows]
    value = {'rows': [{**{k: r[k] for k in LIVE_FIELDS}, 'low_confidence': r.get('low_confidence')} for r in rows],
             'statuses': dict(sorted(Counter(r['status'] for r in rows).items())),
             'final_models': dict(Counter(r['final_model'] for r in rows if r['final_model'])),
             'correct': sum(r['correct'] for r in rows), 'n': len(rows),
             'cost_usd': format(sum((Decimal(r['cost_usd'] or 0) for r in rows), Decimal(0)), 'f'),
             'latency_p50_ms': _pct(lat, 0.5), 'latency_p95_ms': _pct(lat, 0.95),
             'slow_ms': SLOW_MS, 'latency_over_2s': sum(1 for x in lat if x is not None and x > SLOW_MS),
             'slow_gap_ms': _gap(lat)}
    return _section(value, 'runs/06-heldout-live/live.jsonl', 'measured',
                    'live frozen policy on held-out, one request at a time; latency measured end to end')


def _json_section(root, rel, kind, note=''):
    path = Path(root) / rel
    if not path.exists():
        return _na(rel, kind)
    return _section(json.loads(path.read_text()), rel, kind, note)


def load_selection(root):
    comp, pol = Path(root) / 'policies/05/comparison.json', Path(root) / 'policies/05/policy.json'
    if not comp.exists() or not pol.exists():
        return _na('policies/05/comparison.json', 'replayed')
    candidates = json.loads(comp.read_text())
    policy = json.loads(pol.read_text())
    chosen = next(c for c in candidates if c['name'] == policy['name'])
    return _section({'candidates': candidates, 'chosen': chosen, 'policy_sha256': policy['sha256'],
                     'rule': policy['selection']['rule']}, 'policies/05/comparison.json', 'replayed',
                    'validation replay of 32 candidates on recorded responses; selection happened before held-out')


def load_calibration(root):
    m, r = Path(root) / 'models/04/metrics.json', Path(root) / 'models/04/reliability.json'
    if not m.exists() or not r.exists():
        return _na('models/04/metrics.json', 'measured')
    metrics = json.loads(m.read_text())['models']
    rel = json.loads(r.read_text())
    value = {}
    for model, info in metrics.items():
        learner = info['selected_learner']
        value[model] = {'learner': learner, 'base_rate': info['base_rate'], 'useful': info['useful'],
                        'baseline': info['baseline'], 'learner_metrics': {k: v for k, v in info['learners'][learner].items()
                                                                           if not isinstance(v, (dict, list))},
                        'reliability': rel[model][learner]}
    return _section(value, 'models/04/metrics.json, models/04/reliability.json', 'measured',
                    'out-of-fold predictions on train (grouped CV); held-out never used')


def load_ops(root):
    d = Path(root) / 'runs' / '07-aws'
    if not d.exists():
        return _na('runs/07-aws/', 'measured')
    return _section({p.stem: json.loads(p.read_text()) for p in sorted(d.glob('*.json'))}, 'runs/07-aws/*.json',
                    'measured', 'staging deployment checks; stack torn down the same day')


def load_spend(root):
    runs = {}
    for d in sorted((Path(root) / 'runs').glob('*')):
        run = d / 'run.json'
        if run.exists():
            doc = json.loads(run.read_text())
            if doc.get('spent_usd') is not None:
                runs[d.name] = doc['spent_usd']
    smoke = Path(root) / 'runs/07-aws/smoke.json'
    if smoke.exists():
        runs['07-aws smoke'] = json.loads(smoke.read_text()).get('est_cost_usd')
    total = sum((Decimal(v) for v in runs.values() if v), Decimal(0))
    return _section({'runs': runs, 'total_usd': format(total, 'f')}, 'runs/*/run.json, runs/07-aws/smoke.json',
                    'estimated', 'list-price estimates from logged tokens; billing is reconciled separately')


def load_billing(root):
    path = Path(root) / 'runs' / 'billing' / 'reconciliation.json'
    if path.exists():
        return _section(json.loads(path.read_text()), 'runs/billing/reconciliation.json', 'status')
    return _section({'status': 'pending', 'detail': 'usage matches logged tokens; billed cost not yet posted'},
                    'PROGRESS.md (03-L4, 06-L4, 07-L8)', 'status')


def load_all(root):
    root = Path(root)
    return {'tasks': load_tasks(root), 'live': load_live(root),
            'gates': _json_section(root, 'runs/06/gates.json', 'mixed',
                                   'G1 and G2 from the paired replay; G3 from measured latency'),
            'replay': _json_section(root, 'runs/06/replay.json', 'replayed'),
            'selection': load_selection(root), 'calibration': load_calibration(root), 'ops': load_ops(root),
            'spend': load_spend(root), 'billing': load_billing(root),
            'not_executed': _section(NOT_EXECUTED, 'PROGRESS.md', 'status')}


def _rate_rows(groups):
    out = []
    for key, rs in sorted(groups.items(), key=lambda kv: (-len(kv[1]), str(kv[0]))):
        out.append({'key': key, 'n': len(rs), 'accuracy': round(sum(bool(r['correct']) for r in rs) / len(rs), 6),
                    'small': len(rs) < SMALL_N})
    return out


def raw_records(root):
    """FinQA records by id (git-ignored raw files), or None when absent. Descriptive slicing only."""
    try:
        from .exclusions import load_split_context
        _, _, by_id = load_split_context(Path(root) / 'data' / 'finqa', Path(root) / 'data' / 'splits' / 'split_manifest.json')
        return by_id
    except Exception:  # noqa: BLE001 - raw data is optional
        return None


def _evidence(rec):
    kinds = {k.split('_')[0] for k in (rec['qa'].get('gold_inds') or {})}
    return 'table+text' if kinds >= {'table', 'text'} else (kinds.pop() if len(kinds) == 1 else 'none')


def _answer_type(rec):
    a = str(rec['qa'].get('answer', '')).strip().lower()
    if a.endswith('%'):
        return 'percent'
    if a in ('yes', 'no'):
        return 'yes/no'
    try:
        float(a.replace(',', '').replace('$', ''))
        return 'number'
    except ValueError:
        return 'other'


def _length(rec):
    n = len(rec['qa']['question'].split())
    return '≤ 10 words' if n <= 10 else '11-15 words' if n <= 15 else '16-20 words' if n <= 20 else '> 20 words'


def live_slices(rows):
    """Live frozen policy: outcome by status and validator low-confidence flag (descriptive)."""
    groups = defaultdict(list)
    for r in rows:
        groups[(r['status'], 'low confidence' if r.get('low_confidence') else 'validator accepted')].append(r)
    return {'descriptive_only': True, 'status_confidence': _rate_rows(groups)}


def slices(tasks, split, records=None):
    """Descriptive slices of one split. Never used to choose or tune a policy.
    records (raw FinQA by id) adds evidence type, answer type and question length; labels describe, never route."""
    rows = [r for r in tasks if r['split'] == split]
    outcome = Counter((r['model'], r['outcome']) for r in rows)
    unit, company = defaultdict(list), defaultdict(list)
    per_task = defaultdict(int)
    for r in rows:
        unit[(r['model'], r['declared_unit'] or 'none')].append(r)
        company[r['company_year']].append(r)
        per_task[r['task_id']] += r['correct']
    coverage = Counter(per_task.values())
    extra = {'raw_slices': 'needs raw FinQA (data/finqa); not in Git'}
    if records is not None:
        extra = {'raw_slices': 'from data/finqa (local)'}
        for name, fn in (('evidence', _evidence), ('answer_type', _answer_type), ('question_length', _length)):
            g = defaultdict(list)
            for r in rows:
                g[(r['model'], fn(records[r['task_id']]))].append(r)
            extra[name] = _rate_rows(g)
    return {'split': split, 'descriptive_only': True, **extra,
            'outcome': [{'model': m, 'outcome': o, 'n': n} for (m, o), n in sorted(outcome.items())],
            'declared_unit': _rate_rows(unit), 'company_year': _rate_rows(company),
            'coverage': [{'key': f'{k} of 3 models correct', 'n': coverage[k]} for k in range(4)]}


def savings_ceiling(tasks, split='heldout', premium='us.amazon.nova-pro-v1:0'):
    """Hindsight upper bound (descriptive only, never used to choose a policy): route each task to the cheapest
    model that answered it correctly. Returns the cost-per-correct reduction vs always using premium."""
    by = defaultdict(dict)
    for r in tasks:
        if r['split'] == split:
            by[r['task_id']][r['model']] = r
    order = sorted({m for v in by.values() for m in v}, key=lambda m: (m == premium, m))
    order.sort(key=lambda m: sum(float(v[m]['cost_usd']) for v in by.values()))
    prem = [v[premium] for v in by.values()]
    prem_cpc = sum(float(x['cost_usd']) for x in prem) / sum(bool(x['correct']) for x in prem)
    cost = solved = cheaper = 0
    for v in by.values():
        m = next((m for m in order if v[m]['correct']), None)
        cost += float(v[m or order[0]]['cost_usd'])
        solved += m is not None
        cheaper += m is not None and m != premium
    return {'split': split, 'reduction': round(1 - (cost / solved) / prem_cpc, 6), 'solvable': solved,
            'cheaper_model_correct': cheaper, 'kind': 'hindsight upper bound (descriptive)'}


def headline(data):
    """Prose for the app, demo and summary, built from the data (gate thresholds from study.py)."""
    from .study import ACCURACY_FLOOR, COST_GATE, LATENCY_RATIO
    g, live = data['gates']['value'], data['live']['value']
    out = {'cost_gate': float(COST_GATE), 'accuracy_floor': ACCURACY_FLOOR, 'latency_ratio': float(LATENCY_RATIO)}
    if g:
        out['cost'] = (f"The frozen policy matched Nova Pro's accuracy ({g['G2']['difference'] * 100:+.2f} pp) and was "
                       f"{g['G1']['reduction']:.1%} cheaper per correct answer (stretch target {float(COST_GATE):.0%}: "
                       f"{'met' if g['G1']['pass'] else 'not met'}).")
    tasks = data['tasks']['value']
    if tasks:
        c = savings_ceiling(tasks)
        out['ceiling'] = (f"Savings ceiling (hindsight, descriptive): a cheaper model answered {c['cheaper_model_correct']} "
                          f"of {c['solvable']} solvable questions; perfect routing would cut cost per correct by "
                          f"{c['reduction']:.0%}.")
    if live:
        pro = live['final_models'].get('us.amazon.nova-pro-v1:0', 0)
        out['routing'] = f"Live, it sent {pro} of {live['n']} requests to Nova Pro."
        gap = live['slow_gap_ms']
        out['latency'] = (f"{live['latency_over_2s']} of {live['n']} live requests took over {live['slow_ms'] / 1000:.0f} s; "
                          f"that group sits {gap / 1000:.1f} s above the rest (median to median), consistent with one retry "
                          'backoff. The live run did not log attempts, so this is not confirmed.' if gap is not None else '')
    return out


def _short(model):
    return model.replace('us.amazon.', '').replace('-v1:0', '') if model else '-'


def summary_html(data):
    """One static page (no scripts) for phone viewing."""
    e = html.escape
    parts = ['<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
             '<title>AgentRoute summary</title><style>body{font-family:system-ui;margin:1rem;max-width:56rem}'
             'table{border-collapse:collapse;margin:.5rem 0}td,th{border:1px solid #ccc;padding:.25rem .5rem;'
             'text-align:right}th:first-child,td:first-child{text-align:left}.k{color:#666;font-size:.85em}</style>'
             '</head><body><h1>AgentRoute: cost-aware routing for financial QA</h1>']
    g = data['gates']['value']
    h = headline(data)
    if g:
        parts.append(f'<h2>Held-out verdict: {e(g["verdict"].upper())}</h2><p class="k">{e(data["gates"]["note"])}</p>'
                     '<table><tr><th>Gate</th><th>Result</th><th>Value</th><th>95% CI</th></tr>')
        parts.append(f'<tr><td>G1 cost per success ≥{h["cost_gate"]:.0%} lower (replayed)</td><td>{"PASS" if g["G1"]["pass"] else "FAIL"}</td>'
                     f'<td>{g["G1"]["reduction"]:.2%}</td><td>{g["G1"]["reduction_ci"]}</td></tr>')
        parts.append(f'<tr><td>G2 accuracy within {h["accuracy_floor"] * 100:.0f} pp (replayed)</td><td>{"PASS" if g["G2"]["pass"] else "FAIL"}</td>'
                     f'<td>{g["G2"]["difference"]:+.4f}</td><td>{g["G2"]["ci"]}</td></tr>')
        parts.append(f'<tr><td>G3 p95 ≤ {h["latency_ratio"]}× premium (measured)</td><td>{"PASS" if g["G3"]["pass"] else "FAIL"}</td>'
                     f'<td>{g["G3"]["policy_p95_ms"]} vs {g["G3"]["premium_p95_ms"]} ms</td><td>-</td></tr></table>')
    tasks = data['tasks']['value']
    if tasks:
        parts.append('<h2>Single models (measured matrix)</h2><table><tr><th>Split / model</th><th>n</th><th>Accuracy</th>'
                     '<th>Cost per correct (estimated USD)</th><th>p95 ms</th></tr>')
        for r in model_summary(tasks):
            parts.append(f'<tr><td>{e(r["split"])} / {e(_short(r["model"]))}</td><td>{r["n"]}</td><td>{r["accuracy"]:.3f}</td>'
                         f'<td>{r["cost_per_correct"]}</td><td>{r["latency_p95_ms"]}</td></tr>')
        parts.append('</table>')
    live = data['live']['value']
    if live:
        parts.append(f'<h2>Live frozen policy on held-out (measured)</h2><p>{live["correct"]}/{live["n"]} correct; '
                     f'statuses {e(str(live["statuses"]))}; routed to {e(str({_short(k): v for k, v in live["final_models"].items()}))}; '
                     f'p50/p95 {live["latency_p50_ms"]}/{live["latency_p95_ms"]} ms; {e(h.get("latency", ""))}</p>')
    s = data['spend']['value']
    parts.append(f'<h2>Spend</h2><p>Total estimated ${e(s["total_usd"])} (estimated from tokens at list price). '
                 f'Billing: {e(data["billing"]["value"]["status"])}.</p>')
    parts.append('<h2>Not executed</h2><ul>' + ''.join(f'<li><b>{e(a)}</b>: {e(b)}</li>' for a, b in NOT_EXECUTED) + '</ul>')
    parts.append('<p class="k">Generated from committed run files by src/agentroute/dashboard_data.py. '
                 'Labels: measured = observed in a run; replayed = recomputed from recorded responses; '
                 'estimated = list-price arithmetic.</p></body></html>')
    return '\n'.join(parts)


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.dashboard_data')
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        data = load_all(args.root)
    except DataError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    slim = {k: {**v, 'value': v['value'] if k not in ('tasks', 'live') else f'{len(v["value"]) if k == "tasks" else v["value"]["n"]} rows'
                if v['value'] is not None else None} for k, v in data.items()}
    if data['tasks']['value']:
        slim['model_summary'] = model_summary(data['tasks']['value'])
        slim['heldout_slices'] = slices(data['tasks']['value'], 'heldout')
    (args.out / 'dashboard.json').write_text(json.dumps(slim, indent=2, sort_keys=True, default=str) + '\n', encoding='utf-8')
    (args.out / 'summary.html').write_text(summary_html(data), encoding='utf-8')
    print(f'wrote {args.out}/dashboard.json and summary.html')
    return 0


if __name__ == '__main__':
    sys.exit(main())
