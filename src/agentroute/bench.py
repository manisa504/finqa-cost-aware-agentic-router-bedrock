"""Benchmark harness: one row per model call, totals per (task, model).

Offline (milestone 02):
    python -m src.agentroute.bench --split pilot --script fixtures/fake_script_demo.json \\
        --prices fixtures/prices_fixture.json --models fake-economy,fake-premium --out build/bench-fake
Live (milestone 03), always preview first with --dry-run:
    python -m src.agentroute.bench --provider bedrock --profile research --region us-east-2 \\
        --split pilot --models <ids> --prices data/pricing/<snapshot>.json --ceiling-usd 5 \\
        --run-dir runs/03-pilot [--dry-run] [--mark-uncertain-as-error]

Live runs keep an append-only journal (intent before each call, result after), reserve the
worst-case cost of every call against the ceiling, resume without re-calling completed work,
and refuse to continue past a call whose outcome is unknown. Held-out is refused until 06.
"""
import argparse
import hashlib
import json
import math
import os
import random
import sys
import time
from decimal import Decimal
from pathlib import Path

from .audit import AuditError
from .exclusions import load_split_context
from .grader import GRADER_VERSION, AmbiguousLabel, grade, make_gold
from .outputs import OutputError, write_dir
from .pricing import PricingError, load_prices  # noqa: F401  (re-exported for callers)
from .prompt import PROMPT_VERSION, build_prompt, prompt_sha256
from .providers import RETRYABLE_ERRORS, FakeProvider, Response, load_script
from .schema import project_request

SPLITS = ('train', 'validation', 'pilot', 'heldout')
SEALED = ('heldout',)
SEAL_PATH = Path('policies/heldout_seal.json')  # committed: the one policy allowed to see held-out (spec 06)
MAX_RETRIES = 2
DEFAULT_MAX_TOKENS = 512
CHARS_PER_TOKEN_FLOOR = Decimal('2.5')  # conservative: real prompts average ~3.5 chars per token
BACKOFF_SECONDS = 2
_USD = Decimal('0.000000000001')
_RATE = Decimal('0.0001')
_MILLION = Decimal(10 ** 6)


class BenchError(Exception):
    pass


def _q(value):
    return value.quantize(_USD)


def _usd(value):
    return None if value is None else format(_q(Decimal(value)), 'f')


def _rate(numerator, denominator):
    return None if not denominator else format((Decimal(numerator) / Decimal(denominator)).quantize(_RATE), 'f')


def _attempt_cost(response, price):
    if response.input_tokens is None or response.output_tokens is None:
        return None
    pin, pout = price
    return _q((Decimal(response.input_tokens) * pin + Decimal(response.output_tokens) * pout) / _MILLION)


def reservation(prompt, price, max_tokens):
    """Worst-case cost of one call: generous input estimate plus the full output cap."""
    pin, pout = price
    est_input = math.ceil(Decimal(len(prompt)) / CHARS_PER_TOKEN_FLOOR)
    return _q((Decimal(est_input) * pin + Decimal(max_tokens) * pout) / _MILLION)


def _sum_or_none(values):
    values = list(values)
    return None if any(v is None for v in values) else sum(values)


def _compliant(task):
    """Valid JSON with a declared unit, or the prompt's own abstain form {"answer": null, ...}."""
    return task['format'] == 'json' and (task['declared_unit'] is not None or task['outcome'] == 'abstain')


def _is_live(provider):
    return getattr(provider, 'name', 'fake') != 'fake'


def _check_request(split, prices, models, unseal_policy=None):
    if split not in SPLITS:
        raise BenchError(f'unknown split: {split}')
    if unseal_policy is not None and split not in SEALED:
        raise BenchError('--unseal-heldout applies to the held-out split only')
    if split in SEALED and unseal_policy is None:
        raise BenchError(f'{split}: sealed; unseal only with the frozen policy (--unseal-heldout policy.json)')
    if unseal_policy is not None and not set(unseal_policy['params']['models']) <= set(models):
        raise BenchError('the frozen policy uses models that are not in --models')
    missing = [m for m in models if m not in prices['models']]
    if missing or not models:
        raise BenchError(f'unknown model or missing price: {", ".join(missing) or "(none given)"}')


def read_seal(seal_path, policy_sha):
    """True if held-out is already unsealed for this policy; refuses any other policy. Never writes."""
    if seal_path is None:
        raise BenchError('unsealing held-out needs a seal file (default policies/heldout_seal.json)')
    seal_path = Path(seal_path)
    if not seal_path.exists():
        return False
    sealed = json.loads(seal_path.read_text(encoding='utf-8')).get('policy_sha256')
    if sealed != policy_sha:
        raise BenchError(f'heldout: already unsealed for policy {str(sealed)[:12]}; refusing policy {policy_sha[:12]}')
    return True


def _write_seal(seal_path, policy_sha, experiment_id, unsealed_at):
    seal_path = Path(seal_path)
    seal_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = seal_path.with_suffix('.tmp')
    tmp.write_text(json.dumps({'policy_sha256': policy_sha, 'experiment_id': experiment_id,
                               'unsealed_at': unsealed_at}, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    os.replace(tmp, seal_path)


def _check_unseal(unseal_policy, hashes):
    if unseal_policy is not None and unseal_policy.get('split_manifest_sha256') != hashes['split_manifest']:
        raise BenchError('the frozen policy was selected on a different split manifest')


def _load_tasks(data_dir, split_manifest_path, exclusions_path, split):
    """Checksum-verified (task_id, gold, prompt) triples for a split, minus grader exclusions."""
    try:
        raw_manifest, manifest, by_id = load_split_context(data_dir, split_manifest_path)
    except AuditError as exc:
        raise BenchError(exc.errors[0]) from None
    exclusions_raw = Path(exclusions_path).read_bytes()
    exclusions = json.loads(exclusions_raw)
    if exclusions.get('split_manifest_sha256') != hashlib.sha256(raw_manifest).hexdigest():
        raise BenchError('grader_exclusions.json was built for a different split manifest')
    if exclusions.get('grader_version') != GRADER_VERSION:
        raise BenchError('grader_exclusions.json was built by a different grader version')
    excluded = exclusions['excluded']
    tasks = []
    for task_id in sorted(manifest['splits'][split]):
        if task_id in excluded:
            continue
        record = by_id[task_id]
        try:
            gold = make_gold(record['qa']['answer'], record['qa']['exe_ans'])
        except AmbiguousLabel:
            raise BenchError(f'{task_id}: ambiguous label is not in grader_exclusions.json') from None
        tasks.append((task_id, gold, build_prompt(project_request(record))))
    hashes = {'split_manifest': hashlib.sha256(raw_manifest).hexdigest(),
              'exclusions': hashlib.sha256(exclusions_raw).hexdigest()}
    return tasks, len(manifest['splits'][split]), hashes


def plan_run(data_dir, split_manifest_path, exclusions_path, split, prices, models,
             max_tokens=DEFAULT_MAX_TOKENS, max_retries=MAX_RETRIES, unseal_policy=None, seal_path=None):
    """Dry run: every first attempt with its reservation, and the maximum exposure. Makes no calls."""
    _check_request(split, prices, models, unseal_policy)
    if unseal_policy is not None:
        read_seal(seal_path, unseal_policy['sha256'])
    tasks, _, hashes = _load_tasks(data_dir, split_manifest_path, exclusions_path, split)
    _check_unseal(unseal_policy, hashes)
    calls = [{'task_id': t, 'model_id': m, 'reservation_usd': reservation(p, prices['models'][m], max_tokens)}
             for t, _, p in tasks for m in models]
    per_model = {}
    for m in models:
        first = sum((c['reservation_usd'] for c in calls if c['model_id'] == m), Decimal(0))
        per_model[m] = {'first_attempts': len(tasks), 'first_attempt_exposure_usd': _usd(first),
                        'max_exposure_usd': _usd(first * (max_retries + 1))}
    first = sum((c['reservation_usd'] for c in calls), Decimal(0))
    return {
        'split': split, 'models': models, 'tasks': len(tasks), 'first_attempts': len(calls),
        'max_calls': len(calls) * (max_retries + 1), 'max_tokens': max_tokens, 'max_retries': max_retries,
        'first_attempt_exposure_usd': _usd(first), 'max_exposure_usd': _usd(first * (max_retries + 1)),
        'per_model': per_model,
        'calls': [dict(c, reservation_usd=_usd(c['reservation_usd'])) for c in calls],
    }


class Journal:
    """Append-only, fsynced record of a live run: header, then intent/attempt pairs, then task rows."""

    def __init__(self, run_dir, header):
        self.dir = Path(run_dir)
        self.path = self.dir / 'journal.jsonl'
        self.records = []
        if self.path.exists():
            self.records = [json.loads(line) for line in self.path.read_text(encoding='utf-8').splitlines() if line]
            existing = self.records[0] if self.records else {}
            if existing.get('experiment_id') != header['experiment_id']:
                raise BenchError(f'journal in {self.dir} belongs to a different experiment; use a new --run-dir')
        else:
            self.dir.mkdir(parents=True, exist_ok=True)
            self.append(header)

    def append(self, record):
        with open(self.path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        self.records.append(record)

    def respond(self, record):
        with open(self.dir / 'responses.jsonl', 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + '\n')
            handle.flush()
            os.fsync(handle.fileno())

    def of(self, kind, task_id, model_id):
        return [r for r in self.records if r['type'] == kind and r['task_id'] == task_id and r['model_id'] == model_id]


def _from_journal(record):
    row = {k: v for k, v in record.items() if k != 'type'}
    row['_cost'] = None if row.get('est_usd') is None else Decimal(row['est_usd'])
    row['_charge'] = Decimal(row['budget_charge_usd']) if row.get('budget_charge_usd') is not None else None
    return row


def run_bench(data_dir, split_manifest_path, exclusions_path, split, provider, prices, models,
              max_retries=MAX_RETRIES, *, run_dir=None, ceiling=None, mark_uncertain_as_error=False,
              sleep=None, unseal_policy=None, seal_path=None):
    """Run every (task, model) of a split. Returns {output name: bytes}; with run_dir also writes them there."""
    live = _is_live(provider)
    if live:
        if prices['label'].upper().startswith('FIXTURE'):
            raise BenchError('FIXTURE prices cannot be used with a live provider')
        if run_dir is None:
            raise BenchError('a live provider needs --run-dir (journal)')
        if ceiling is None:
            raise BenchError('a live provider needs a cost ceiling')
    _check_request(split, prices, models, unseal_policy)
    policy_sha = unseal_policy['sha256'] if unseal_policy else None
    sealed = read_seal(seal_path, policy_sha) if policy_sha else None
    tasks, split_size, hashes = _load_tasks(data_dir, split_manifest_path, exclusions_path, split)
    _check_unseal(unseal_policy, hashes)
    max_tokens = getattr(provider, 'max_tokens', DEFAULT_MAX_TOKENS)
    experiment_id = hashlib.sha256(json.dumps({
        'split': split, 'models': models, 'prompt': PROMPT_VERSION, 'grader': GRADER_VERSION,
        'prices': prices['sha256'], 'provider': getattr(provider, 'name', 'unknown'),
        'provider_config': getattr(provider, 'fingerprint', None), 'exclusions': hashes['exclusions'],
        'max_retries': max_retries, 'split_manifest': hashes['split_manifest'],
        **({'heldout_policy': policy_sha} if policy_sha else {}),
    }, sort_keys=True).encode()).hexdigest()[:16]
    journal = None
    unsealed_at = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    if policy_sha and not sealed:  # first unseal: pin this policy before any call is made
        _write_seal(seal_path, policy_sha, experiment_id, unsealed_at)
    if run_dir is not None:
        journal = Journal(run_dir, {'type': 'header', 'experiment_id': experiment_id, 'split': split,
                                    'models': models, 'ceiling_usd': _usd(ceiling) if ceiling is not None else None,
                                    'prices_sha256': prices['sha256'],
                                    **({'heldout_policy_sha256': policy_sha, 'unsealed_at': unsealed_at}
                                       if policy_sha else {})})
    spent = sum((_from_journal(r)['_charge'] or Decimal(0)
                 for r in (journal.records if journal else []) if r['type'] == 'attempt'), Decimal(0))
    jitter = random.Random()

    attempts_rows, task_rows, status = [], [], 'complete'
    for task_id, gold, prompt in tasks:
        prompt_hash = prompt_sha256(prompt)
        for model in models:
            price = prices['models'][model]
            if journal and journal.of('task', task_id, model):
                attempts_rows.extend(_from_journal(r) for r in journal.of('attempt', task_id, model))
                task_rows.append(_from_journal(journal.of('task', task_id, model)[-1]))
                continue
            rows = [_from_journal(r) for r in journal.of('attempt', task_id, model)] if journal else []
            if journal and len(journal.of('intent', task_id, model)) > len(rows):
                intent = journal.of('intent', task_id, model)[-1]
                if not mark_uncertain_as_error:
                    raise BenchError(f'uncertain call: {task_id} {model} attempt {intent["attempt"]} has no result; '
                                     'it may have been billed. Check, then rerun with --mark-uncertain-as-error')
                rows.append(_uncertain_row(experiment_id, task_id, model, intent, prompt_hash))
                journal.append(_journal_record(rows[-1]))
            stop = False
            while not rows or (rows[-1]['error_type'] in RETRYABLE_ERRORS and len(rows) <= max_retries):
                attempt = len(rows) + 1
                reserve = reservation(prompt, price, max_tokens)
                if ceiling is not None and spent + reserve > ceiling:
                    status, stop = 'budget_stop', True
                    break
                if attempt > 1 and sleep is not None:
                    sleep(BACKOFF_SECONDS * 2 ** (attempt - 2) + jitter.uniform(0, 0.5))
                if journal:
                    journal.append({'type': 'intent', 'task_id': task_id, 'model_id': model, 'attempt': attempt,
                                    'reservation_usd': _usd(reserve)})
                try:
                    response = provider.invoke(model, prompt, task_id=task_id, attempt=attempt)
                except Exception:  # noqa: BLE001 - logged as an unretried error, never re-billed blindly
                    response = Response(error_type='exception')
                cost = _attempt_cost(response, price)
                charge = cost if cost is not None else reserve
                spent += charge
                row = _attempt_row(experiment_id, task_id, model, attempt, prompt_hash, gold, response, cost, charge)
                rows.append(row)
                if journal:
                    journal.append(_journal_record(row))
                    journal.respond({'task_id': task_id, 'model_id': model, 'attempt': attempt,
                                     'text': response.text})
            attempts_rows.extend(rows)
            if stop:
                break
            task_rows.append(_task_row(experiment_id, task_id, model, rows))
            if journal:
                journal.append(_journal_record(task_rows[-1], kind='task'))
        if status == 'budget_stop':
            break

    files = _render(attempts_rows, task_rows, models, {
        'experiment_id': experiment_id, 'split': split, 'models': models, 'status': status,
        'provider': getattr(provider, 'name', 'unknown'),
        'provider_config_sha256': getattr(provider, 'fingerprint', None),
        'region': getattr(provider, 'region', None), 'max_tokens': max_tokens,
        'prompt_version': PROMPT_VERSION, 'grader_version': GRADER_VERSION,
        'prices_label': prices['label'], 'prices_sha256': prices['sha256'],
        'prices_retrieved': prices.get('retrieved'),
        'ceiling_usd': _usd(ceiling) if ceiling is not None else None, 'spent_usd': _usd(spent),
        'max_retries': max_retries, 'retry_on': list(RETRYABLE_ERRORS),
        **({'heldout_policy_sha256': policy_sha} if policy_sha else {}),
        'tasks_in_split': split_size, 'tasks_excluded': split_size - len(tasks), 'tasks_run': len(tasks),
        'tasks_completed': len({r['task_id'] for r in task_rows}), 'calls': len(attempts_rows),
        'models_summary_note': ('accuracy counts abstain, invalid and error as incorrect; cost_per_correct is null '
                                'when undefined; spent_usd counts the full reservation for calls without usage'),
    })
    if journal:
        for name, blob in files.items():
            tmp = journal.dir / f'.{name}.tmp'
            tmp.write_bytes(blob)
            os.replace(tmp, journal.dir / name)
    return files


def _attempt_row(experiment_id, task_id, model, attempt, prompt_hash, gold, response, cost, charge):
    result = grade(gold, response.text) if response.error_type is None else None
    return {
        'experiment_id': experiment_id, 'task_id': task_id, 'model_id': model, 'attempt': attempt,
        'prompt_version': PROMPT_VERSION, 'prompt_sha256': prompt_hash,
        'input_tokens': response.input_tokens, 'output_tokens': response.output_tokens,
        'latency_ms': response.latency_ms, 'wall_latency_ms': response.wall_latency_ms,
        'stop_reason': response.stop_reason, 'error_type': response.error_type,
        'response_sha256': (hashlib.sha256(response.text.encode('utf-8')).hexdigest()
                            if isinstance(response.text, str) else None),
        'parsed_answer': result.parsed_answer if result else None,
        'declared_unit': result.declared_unit if result else None,
        'format': result.format if result else None,
        'unit_mismatch': result.unit_mismatch if result else False,
        'outcome': result.outcome if result else 'error',
        'correct': result.correct if result else False,
        'strict_correct': result.strict_correct if result else False,
        'est_usd': _usd(cost), 'budget_charge_usd': _usd(charge), '_cost': cost, '_charge': charge,
    }


def _uncertain_row(experiment_id, task_id, model, intent, prompt_hash):
    charge = Decimal(intent['reservation_usd'])
    return {
        'experiment_id': experiment_id, 'task_id': task_id, 'model_id': model, 'attempt': intent['attempt'],
        'prompt_version': PROMPT_VERSION, 'prompt_sha256': prompt_hash, 'input_tokens': None,
        'output_tokens': None, 'latency_ms': None, 'wall_latency_ms': None, 'stop_reason': None,
        'error_type': 'uncertain', 'response_sha256': None, 'parsed_answer': None, 'declared_unit': None,
        'format': None, 'unit_mismatch': False, 'outcome': 'error', 'correct': False, 'strict_correct': False,
        'est_usd': None, 'budget_charge_usd': _usd(charge), '_cost': None, '_charge': charge,
    }


def _task_row(experiment_id, task_id, model, rows):
    final = rows[-1]
    total_cost = _sum_or_none(r['_cost'] for r in rows)
    return {
        'experiment_id': experiment_id, 'task_id': task_id, 'model_id': model, 'attempts': len(rows),
        'input_tokens': _sum_or_none(r['input_tokens'] for r in rows),
        'output_tokens': _sum_or_none(r['output_tokens'] for r in rows),
        'latency_ms': _sum_or_none(r['latency_ms'] for r in rows),
        'wall_latency_ms': _sum_or_none(r.get('wall_latency_ms') for r in rows),
        'est_usd': _usd(total_cost), 'usage_complete': total_cost is not None,
        'outcome': final['outcome'], 'correct': final['correct'], 'strict_correct': final['strict_correct'],
        'format': final['format'], 'declared_unit': final['declared_unit'], 'unit_mismatch': final['unit_mismatch'],
        '_cost': total_cost,
    }


def _journal_record(row, kind='attempt'):
    return dict({k: v for k, v in row.items() if not k.startswith('_')}, type=kind)


def _render(attempts_rows, task_rows, models, run):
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
    run = dict(run, models=summary)

    def jsonl(items):
        return ''.join(json.dumps({k: v for k, v in item.items() if not k.startswith('_')},
                                  sort_keys=True, ensure_ascii=False) + '\n' for item in items).encode('utf-8')

    return {'attempts.jsonl': jsonl(attempts_rows), 'tasks.jsonl': jsonl(task_rows),
            'run.json': (json.dumps(run, indent=2, sort_keys=True) + '\n').encode('utf-8')}


def _print_plan(plan, args, prices, ceiling):
    print('DRY RUN: no model calls were made.')
    print(f'provider {args.provider}  profile {args.profile}  region {args.region}  split {plan["split"]}')
    print(f'prices: {prices["label"]} (retrieved {prices.get("retrieved")}, sha256 {prices["sha256"][:12]})')
    print(f'{plan["tasks"]} tasks x {len(plan["models"])} models = {plan["first_attempts"]} first attempts; '
          f'up to {plan["max_calls"]} calls with {plan["max_retries"]} retries; maxTokens {plan["max_tokens"]}')
    for model, p in plan['per_model'].items():
        print(f'  {model}: first attempts ${p["first_attempt_exposure_usd"]}, max exposure ${p["max_exposure_usd"]}')
    print(f'max exposure ${plan["max_exposure_usd"]} (first attempts only ${plan["first_attempt_exposure_usd"]})'
          f' vs ceiling ${_usd(ceiling) if ceiling is not None else "none"}')
    if ceiling is not None and Decimal(plan['max_exposure_usd']) > ceiling:
        print('note: the worst case exceeds the ceiling; the run would stop with budget_stop before passing it')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.bench',
                                     description='Benchmark: scripted fake provider offline, or Bedrock live.')
    parser.add_argument('--split', required=True, choices=SPLITS)
    parser.add_argument('--models', required=True, help='comma-separated model IDs')
    parser.add_argument('--prices', required=True, type=Path)
    parser.add_argument('--provider', choices=('fake', 'bedrock'), default='fake')
    parser.add_argument('--script', type=Path, help='fake provider script (JSON)')
    parser.add_argument('--profile', help='AWS profile (bedrock)')
    parser.add_argument('--region', help='AWS region (bedrock)')
    parser.add_argument('--out', type=Path, help='output directory (offline runs without a journal)')
    parser.add_argument('--run-dir', type=Path, help='journaled run directory (required for bedrock)')
    parser.add_argument('--ceiling-usd', type=Decimal)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--mark-uncertain-as-error', action='store_true')
    parser.add_argument('--unseal-heldout', type=Path, help='frozen policy.json (06 only)')
    parser.add_argument('--seal', type=Path, default=SEAL_PATH, help='held-out seal file (committed)')
    parser.add_argument('--data', type=Path, default=Path('data/finqa'))
    parser.add_argument('--splits', type=Path, default=Path('data/splits/split_manifest.json'))
    parser.add_argument('--exclusions', type=Path, default=Path('data/grading/grader_exclusions.json'))
    parser.add_argument('--max-retries', type=int, default=MAX_RETRIES)
    args = parser.parse_args(argv)
    if not 0 <= args.max_retries <= 5:
        parser.error('--max-retries must be between 0 and 5')
    if args.ceiling_usd is not None and not (args.ceiling_usd.is_finite() and args.ceiling_usd > 0):
        parser.error('--ceiling-usd must be a positive amount')
    live = args.provider == 'bedrock'
    if live and not (args.profile and args.region and args.run_dir and args.ceiling_usd):
        parser.error('bedrock needs --profile, --region, --run-dir and --ceiling-usd')
    if not live and not args.script:
        parser.error('the fake provider needs --script')
    if not args.dry_run and not (args.out or args.run_dir):
        parser.error('give --out or --run-dir')
    models = [m.strip() for m in args.models.split(',') if m.strip()]
    try:
        prices = load_prices(args.prices, live=live)
        unseal = None
        if args.unseal_heldout:
            from .policy import FrozenPolicyError, load_frozen
            try:
                unseal = load_frozen(args.unseal_heldout)
            except FrozenPolicyError as exc:
                raise BenchError(str(exc)) from None
        if live and prices['region'] != args.region:
            raise BenchError(f'price snapshot is for {prices["region"]}, not {args.region}')
        if args.dry_run:
            _print_plan(plan_run(args.data, args.splits, args.exclusions, args.split, prices, models,
                                 max_retries=args.max_retries, unseal_policy=unseal, seal_path=args.seal),
                        args, prices, args.ceiling_usd)
            return 0
        if live:
            from .providers_bedrock import BedrockProvider
            provider = BedrockProvider.from_profile(args.profile, args.region)
        else:
            provider = FakeProvider(load_script(args.script))
        files = run_bench(args.data, args.splits, args.exclusions, args.split, provider, prices, models,
                          args.max_retries, run_dir=args.run_dir, ceiling=args.ceiling_usd,
                          mark_uncertain_as_error=args.mark_uncertain_as_error,
                          sleep=time.sleep if live else None, unseal_policy=unseal, seal_path=args.seal)
        if args.run_dir is None:
            write_dir(args.out, files)
    except (BenchError, PricingError) as exc:
        print(str(exc)[:300], file=sys.stderr)
        return 1
    except (OutputError, OSError, ValueError, KeyError) as exc:
        print(f'bench: {type(exc).__name__}: {exc}'[:300], file=sys.stderr)
        return 1
    run = json.loads(files['run.json'])
    print(f"wrote {args.run_dir or args.out}: status {run['status']}, {run['tasks_completed']} of {run['tasks_run']} "
          f"tasks x {len(models)} models, {run['calls']} calls, spent (est.) ${run['spent_usd']} "
          f"(experiment {run['experiment_id']})")
    return 0 if run['status'] == 'complete' else 3


if __name__ == '__main__':
    sys.exit(main())
