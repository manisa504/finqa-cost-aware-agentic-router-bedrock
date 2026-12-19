"""Offline benchmark harness: one row per model call, totals per (task, model).

    python -m src.agentroute.bench --split pilot --script fixtures/fake_script.json \\
        --prices fixtures/prices_fixture.json --models fake-economy,fake-premium --out build/bench-fake

Milestone 02 runs only the scripted fake provider. Held-out is refused until milestone 06.
Missing token usage is never counted as $0: the task total becomes null.
"""
import argparse
import hashlib
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from .audit import AuditError
from .exclusions import load_split_context
from .grader import GRADER_VERSION, AmbiguousLabel, grade, make_gold
from .outputs import OutputError, write_dir
from .prompt import PROMPT_VERSION, build_prompt, prompt_sha256
from .providers import RETRYABLE_ERRORS, FakeProvider, Response, load_script
from .schema import project_request

SPLITS = ('train', 'validation', 'pilot', 'heldout')
SEALED = ('heldout',)
MAX_RETRIES = 2
_USD = Decimal('0.000000000001')
_RATE = Decimal('0.0001')


class BenchError(Exception):
    pass


def load_prices(path):
    raw = Path(path).read_bytes()
    doc = json.loads(raw)
    prices = {}
    for model, entry in doc.get('models', {}).items():
        try:
            pin, pout = Decimal(entry['input_per_million']), Decimal(entry['output_per_million'])
        except (KeyError, TypeError, InvalidOperation):
            raise BenchError(f'prices: invalid entry for {model}') from None
        if not (pin.is_finite() and pout.is_finite()) or pin < 0 or pout < 0:
            raise BenchError(f'prices: invalid entry for {model}')
        prices[model] = (pin, pout)
    return {'label': doc.get('label', ''), 'sha256': hashlib.sha256(raw).hexdigest(), 'models': prices}


def _usd(value):
    return None if value is None else format(value.quantize(_USD), 'f')


def _rate(numerator, denominator):
    return None if not denominator else format((Decimal(numerator) / Decimal(denominator)).quantize(_RATE), 'f')


def _attempt_cost(response, price):
    if response.input_tokens is None or response.output_tokens is None:
        return None
    pin, pout = price
    return (Decimal(response.input_tokens) * pin + Decimal(response.output_tokens) * pout) / Decimal(10 ** 6)


def _compliant(task):
    """Valid JSON with a declared unit, or the prompt's own abstain form {"answer": null, ...}."""
    return task['format'] == 'json' and (task['declared_unit'] is not None or task['outcome'] == 'abstain')


def _sum_or_none(values):
    values = list(values)
    return None if any(v is None for v in values) else sum(values)


def run_bench(data_dir, split_manifest_path, exclusions_path, split, provider, prices, models,
              max_retries=MAX_RETRIES):
    """Run every (task, model) of a split through the provider. Returns {output name: bytes}."""
    if split not in SPLITS:
        raise BenchError(f'unknown split: {split}')
    if split in SEALED:
        raise BenchError(f'{split}: sealed until milestone 06')
    missing = [m for m in models if m not in prices['models']]
    if missing or not models:
        raise BenchError(f'unknown model or missing price: {", ".join(missing) or "(none given)"}')
    try:
        raw_manifest, manifest, by_id = load_split_context(data_dir, split_manifest_path)
    except AuditError as exc:
        raise BenchError(exc.errors[0]) from None
    exclusions = json.loads(Path(exclusions_path).read_bytes())
    if exclusions.get('split_manifest_sha256') != hashlib.sha256(raw_manifest).hexdigest():
        raise BenchError('grader_exclusions.json was built for a different split manifest')
    if exclusions.get('grader_version') != GRADER_VERSION:
        raise BenchError('grader_exclusions.json was built by a different grader version')

    excluded = exclusions['excluded']
    task_ids = [t for t in sorted(manifest['splits'][split]) if t not in excluded]
    experiment_id = hashlib.sha256(json.dumps({
        'split': split, 'models': models, 'prompt': PROMPT_VERSION, 'grader': GRADER_VERSION,
        'prices': prices['sha256'], 'provider': getattr(provider, 'name', 'unknown'),
        'provider_config': getattr(provider, 'fingerprint', None),
        'exclusions': hashlib.sha256(Path(exclusions_path).read_bytes()).hexdigest(),
        'max_retries': max_retries, 'split_manifest': hashlib.sha256(raw_manifest).hexdigest(),
    }, sort_keys=True).encode()).hexdigest()[:16]

    attempts_rows, task_rows = [], []
    for task_id in task_ids:
        record = by_id[task_id]
        try:
            gold = make_gold(record['qa']['answer'], record['qa']['exe_ans'])
        except AmbiguousLabel:
            raise BenchError(f'{task_id}: ambiguous label is not in grader_exclusions.json') from None
        prompt = build_prompt(project_request(record))
        prompt_hash = prompt_sha256(prompt)
        for model in models:
            rows = []
            for attempt in range(1, max_retries + 2):
                try:
                    response = provider.invoke(model, prompt, task_id=task_id, attempt=attempt)
                except Exception:  # noqa: BLE001 - logged as an unretried error, never re-billed blindly
                    response = Response(error_type='exception')
                cost = _attempt_cost(response, prices['models'][model])
                if response.error_type is None:
                    result = grade(gold, response.text)
                    outcome, correct, strict = result.outcome, result.correct, result.strict_correct
                else:
                    result, outcome, correct, strict = None, 'error', False, False
                rows.append({
                    'experiment_id': experiment_id, 'task_id': task_id, 'model_id': model,
                    'attempt': attempt, 'prompt_version': PROMPT_VERSION, 'prompt_sha256': prompt_hash,
                    'input_tokens': response.input_tokens, 'output_tokens': response.output_tokens,
                    'latency_ms': response.latency_ms, 'stop_reason': response.stop_reason,
                    'error_type': response.error_type,
                    'response_sha256': (hashlib.sha256(response.text.encode('utf-8')).hexdigest()
                                        if isinstance(response.text, str) else None),
                    'parsed_answer': result.parsed_answer if result else None,
                    'declared_unit': result.declared_unit if result else None,
                    'format': result.format if result else None,
                    'unit_mismatch': result.unit_mismatch if result else False,
                    'outcome': outcome, 'correct': correct, 'strict_correct': strict,
                    'est_usd': _usd(cost), '_cost': cost,
                })
                if response.error_type not in RETRYABLE_ERRORS:
                    break
            final = rows[-1]
            total_cost = _sum_or_none(r['_cost'] for r in rows)
            task_rows.append({
                'experiment_id': experiment_id, 'task_id': task_id, 'model_id': model,
                'attempts': len(rows),
                'input_tokens': _sum_or_none(r['input_tokens'] for r in rows),
                'output_tokens': _sum_or_none(r['output_tokens'] for r in rows),
                'latency_ms': _sum_or_none(r['latency_ms'] for r in rows),
                'est_usd': _usd(total_cost), 'usage_complete': total_cost is not None,
                'outcome': final['outcome'], 'correct': final['correct'],
                'strict_correct': final['strict_correct'], 'format': final['format'],
                'declared_unit': final['declared_unit'], 'unit_mismatch': final['unit_mismatch'],
                '_cost': total_cost,
            })
            attempts_rows.extend(rows)

    summary = {}
    for model in models:
        mine = [t for t in task_rows if t['model_id'] == model]
        correct = sum(t['correct'] for t in mine)
        total = _sum_or_none(t['_cost'] for t in mine)
        outcomes = {}
        for t in mine:
            outcomes[t['outcome']] = outcomes.get(t['outcome'], 0) + 1
        summary[model] = {
            'tasks': len(mine), 'correct': correct, 'strict_correct': sum(t['strict_correct'] for t in mine),
            'accuracy': _rate(correct, len(mine)),
            'strict_accuracy': _rate(sum(t['strict_correct'] for t in mine), len(mine)),
            'format_compliance': _rate(sum(_compliant(t) for t in mine), len(mine)),
            'outcomes': dict(sorted(outcomes.items())),
            'usage_incomplete_tasks': sum(not t['usage_complete'] for t in mine),
            'est_usd_total': _usd(total),
            'cost_per_correct': _usd(total / correct) if total is not None and correct else None,
        }
    run = {
        'experiment_id': experiment_id, 'split': split, 'models': models,
        'provider': getattr(provider, 'name', 'unknown'),
        'provider_config_sha256': getattr(provider, 'fingerprint', None), 'prompt_version': PROMPT_VERSION,
        'grader_version': GRADER_VERSION, 'prices_label': prices['label'], 'prices_sha256': prices['sha256'],
        'max_retries': max_retries, 'retry_on': list(RETRYABLE_ERRORS),
        'tasks_in_split': len(manifest['splits'][split]), 'tasks_excluded': len(manifest['splits'][split]) - len(task_ids),
        'tasks_run': len(task_ids), 'calls': len(attempts_rows), 'models_summary_note':
            'accuracy counts abstain, invalid and error as incorrect; cost_per_correct is null when undefined',
        'models': summary,
    }

    def jsonl(items):
        return ''.join(json.dumps({k: v for k, v in item.items() if not k.startswith('_')},
                                  sort_keys=True, ensure_ascii=False) + '\n' for item in items).encode('utf-8')

    return {'attempts.jsonl': jsonl(attempts_rows), 'tasks.jsonl': jsonl(task_rows),
            'run.json': (json.dumps(run, indent=2, sort_keys=True) + '\n').encode('utf-8')}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.bench',
                                     description='Offline benchmark with the scripted fake provider.')
    parser.add_argument('--split', required=True, choices=SPLITS)
    parser.add_argument('--models', required=True, help='comma-separated model IDs')
    parser.add_argument('--script', required=True, type=Path, help='fake provider script (JSON)')
    parser.add_argument('--prices', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--data', type=Path, default=Path('data/finqa'))
    parser.add_argument('--splits', type=Path, default=Path('data/splits/split_manifest.json'))
    parser.add_argument('--exclusions', type=Path, default=Path('data/grading/grader_exclusions.json'))
    parser.add_argument('--max-retries', type=int, default=MAX_RETRIES)
    args = parser.parse_args(argv)
    if not 0 <= args.max_retries <= 5:
        parser.error('--max-retries must be between 0 and 5')
    models = [m.strip() for m in args.models.split(',') if m.strip()]
    try:
        prices = load_prices(args.prices)
        provider = FakeProvider(load_script(args.script))
        files = run_bench(args.data, args.splits, args.exclusions, args.split, provider, prices,
                          models, args.max_retries)
        write_dir(args.out, files)
    except BenchError as exc:
        print(str(exc)[:200], file=sys.stderr)
        return 1
    except (OutputError, OSError, ValueError, KeyError) as exc:
        print(f'bench: {type(exc).__name__}: {exc}'[:200], file=sys.stderr)
        return 1
    run = json.loads(files['run.json'])
    print(f"wrote {args.out}: {run['tasks_run']} tasks x {len(models)} models, {run['calls']} calls "
          f"(experiment {run['experiment_id']})")
    return 0


if __name__ == '__main__':
    sys.exit(main())
