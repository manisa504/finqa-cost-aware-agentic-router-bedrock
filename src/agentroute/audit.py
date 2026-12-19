"""Audit the landed FinQA files and lock grouped question splits.

    python -m src.agentroute.audit --data data/finqa --out data/splits --seed 20261219

Writes audit.json, quarantine.jsonl and split_manifest.json. Outputs hold IDs,
counts and hashes only, never report text or label values. Offline; no network.
Exit codes: 0 success, 1 integrity, data or output problem, 2 usage error.
"""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from .outputs import OutputError, write_dir
from .review import answers_disagree, classify_answer, rounding_explains
from .schema import InputError, load_records, record_errors

RULES_VERSION = '01.2'
TARGETS = {'heldout': 500, 'validation': 500, 'train': 1000}
PILOT = 50
GROUP_CAP = 20  # max questions one company-year may contribute to a split (spec 02 decision 1)
DEVELOPMENT_FILES = ('train.json', 'dev.json')
HELDOUT_FILE = 'test.json'
FILE_ORDER = ('train.json', 'dev.json', 'test.json', 'private_test.json')
GROUP_KEY_DOC = 'COMPANY/YYYY from filename COMPANY/YYYY/page_N.pdf'
OUTPUT_FILES = ('audit.json', 'quarantine.jsonl', 'split_manifest.json')

_FILENAME = re.compile(r'([A-Z0-9][A-Z0-9.\-]*)/(\d{4})/page_\d+\.pdf')
_SAFE_NAME = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.\-]*\.json')

Q1, Q2, Q3, Q4 = 'Q1_empty_answer', 'Q2_answer_mismatch', 'Q3_duplicate_question', 'Q4_invalid_record'


class AuditError(Exception):
    """The data cannot be audited or split. Holds one-line messages."""

    def __init__(self, errors):
        self.errors = [errors] if isinstance(errors, str) else list(errors)
        super().__init__('\n'.join(self.errors))


def group_key(filename):
    """'COMPANY/YYYY' for a FinQA filename, or None if it does not match the pattern."""
    if not isinstance(filename, str):
        return None
    match = _FILENAME.fullmatch(filename)
    return f'{match.group(1)}/{match.group(2)}' if match else None


def _text(value):
    """value if it is a string, else None. Malformed IDs and filenames never reach a set or dict."""
    return value if isinstance(value, str) else None


def _normalise_question(text):
    return ' '.join(text.lower().split())


def _file_order(name):
    return (FILE_ORDER.index(name) if name in FILE_ORDER else len(FILE_ORDER), name)


def load_verified(data_dir):
    """Read manifest.json and every file it lists; verify SHA-256 before parsing."""
    data_dir = Path(data_dir)
    try:
        manifest = load_records((data_dir / 'manifest.json').read_bytes())
    except OSError:
        raise AuditError('manifest.json: missing or unreadable') from None
    except InputError as exc:
        raise AuditError(f'manifest.json: {exc.errors[0]}') from None
    entries = manifest.get('files') if isinstance(manifest, dict) else None
    if not isinstance(entries, list) or not entries:
        raise AuditError('manifest.json: no files listed')

    errors, raws = [], {}
    for entry in entries:
        name = entry.get('file') if isinstance(entry, dict) else None
        if not isinstance(name, str) or not _SAFE_NAME.fullmatch(name):
            errors.append('manifest.json: invalid file entry')
            continue
        try:
            raw = (data_dir / name).read_bytes()
        except OSError:
            errors.append(f'{name}: missing')
            continue
        if hashlib.sha256(raw).hexdigest() != entry.get('sha256'):
            errors.append(f'{name}: SHA-256 does not match manifest')
            continue
        raws[name] = raw
    for required in (*DEVELOPMENT_FILES, HELDOUT_FILE):
        if required not in raws and not any(e.startswith(f'{required}:') for e in errors):
            errors.append(f'{required}: not listed in manifest')
    if errors:
        raise AuditError(errors)

    datasets = {}
    for name in sorted(raws, key=_file_order):
        try:
            records = load_records(raws[name])
        except InputError as exc:
            raise AuditError(f'{name}: {exc.errors[0].removeprefix("input: ")}') from None
        if not isinstance(records, list):
            raise AuditError(f'{name}: top level must be a list of records')
        datasets[name] = records
    source = {'commit': manifest.get('source_commit'),
              'sha256': {n: hashlib.sha256(raws[n]).hexdigest() for n in datasets}}
    return datasets, source


def _is_labeled(records):
    """True when every record that has a qa object carries an answer (and at least one does).

    Malformed records are not evidence of an unlabeled file; quarantine handles them as Q4.
    """
    qas = [r['qa'] for r in records if isinstance(r, dict) and isinstance(r.get('qa'), dict)]
    return bool(qas) and all('answer' in qa for qa in qas)


def quarantine(datasets, pool_files):
    """Return quarantine entries (in pool order) for every record of the labeled pool."""
    entries, seen_ids, seen_questions = [], set(), set()
    for name in pool_files:
        for index, rec in enumerate(datasets[name]):
            row_key = f'{name}:{index}'
            rid = rec.get('id') if isinstance(rec, dict) else None
            invalid = (record_errors(rec) or group_key(rec.get('filename')) is None
                       or not isinstance(rec['qa']['answer'], str) or rid in seen_ids)
            if isinstance(rid, str):
                seen_ids.add(rid)
            if invalid:
                entries.append({'id': rid if isinstance(rid, str) else None, 'row_key': row_key,
                                'source_file': name, 'reasons': [Q4]})
                continue
            qa, reasons = rec['qa'], []
            if not qa['answer'].strip():
                reasons.append(Q1)
            elif (classify_answer(qa['answer']) == 'plain'
                  and answers_disagree(qa['answer'], qa['exe_ans'])
                  and not rounding_explains(qa['answer'], qa['exe_ans'])):
                reasons.append(Q2)
            question_key = (rec['filename'], _normalise_question(qa['question']))
            if question_key in seen_questions:
                reasons.append(Q3)
            seen_questions.add(question_key)
            if reasons:
                entries.append({'id': rid, 'row_key': row_key, 'source_file': name, 'reasons': reasons})
    return entries


def profile(datasets, pool_files, entries):
    files = []
    for name, records in datasets.items():
        rows = [r for r in records if isinstance(r, dict)]
        positions = defaultdict(list)
        for index, rec in enumerate(records):
            rid = _text(rec.get('id')) if isinstance(rec, dict) else None
            if rid is not None:
                positions[rid].append(f'{name}:{index}')
        repeated = [{'id': rid, 'row_keys': keys} for rid, keys in positions.items() if len(keys) > 1]
        files.append({
            'file': name,
            'sha256_matches_manifest': True,
            'records': len(records),
            'unique_ids': len(positions),
            'labeled': _is_labeled(records),
            'pages': len({_text(r.get('filename')) for r in rows} - {None}),
            'groups': len({group_key(r.get('filename')) for r in rows} - {None}),
            'bad_filenames': sum(group_key(r.get('filename')) is None for r in rows),
            'invalid_records': sum(bool(record_errors(r)) for r in records),
            'repeated_ids': repeated,
            'field_presence': {
                'top': dict(sorted(Counter(k for r in rows for k in r).items())),
                'qa': dict(sorted(Counter(k for r in rows if isinstance(r.get('qa'), dict)
                                          for k in r['qa']).items())),
            },
        })

    def keys(name, fn):
        return {fn(r) for r in datasets[name] if isinstance(r, dict)} - {None}

    overlap = [{'a': a, 'b': b,
                'ids': len(keys(a, lambda r: _text(r.get('id'))) & keys(b, lambda r: _text(r.get('id')))),
                'pages': len(keys(a, lambda r: _text(r.get('filename')))
                             & keys(b, lambda r: _text(r.get('filename')))),
                'groups': len(keys(a, lambda r: group_key(r.get('filename')))
                              & keys(b, lambda r: group_key(r.get('filename'))))}
               for a, b in combinations(datasets, 2)]
    reasons = Counter(reason for e in entries for reason in e['reasons'])
    return {
        'rules_version': RULES_VERSION,
        'files': files,
        'overlap': overlap,
        'labeled_pool': {
            'files': list(pool_files),
            'records': sum(len(datasets[n]) for n in pool_files),
            'groups': len(set().union(*(keys(n, lambda r: group_key(r.get('filename')))
                                        for n in pool_files))),
        },
        'duplicate_page_questions': reasons[Q3],
        'quarantine': dict(sorted(reasons.items()), total=len(entries)),
    }


def _take(ids_by_group, rng, target, label, cap):
    """Shuffled groups (at most `cap` questions each) until the target is reached, then an exact sample."""
    order = sorted(ids_by_group)
    rng.shuffle(order)
    chosen, pool = [], []
    for group in order:
        if len(pool) >= target:
            break
        chosen.append(group)
        ids = sorted(ids_by_group[group])
        pool.extend(ids if len(ids) <= cap else rng.sample(ids, cap))
    if len(pool) < target:
        raise AuditError(f'{label}: need {target} clean questions, only {len(pool)} available')
    return set(chosen), sorted(rng.sample(sorted(pool), target))


def build_splits(datasets, pool_files, entries, seed, targets, pilot, cap):
    excluded_rows = {e['row_key'] for e in entries}
    clean = defaultdict(lambda: defaultdict(list))  # file -> group -> ids
    for name in pool_files:
        for index, rec in enumerate(datasets[name]):
            if f'{name}:{index}' not in excluded_rows:
                clean[name][group_key(rec['filename'])].append(rec['id'])

    heldout_groups, heldout = _take(clean[HELDOUT_FILE], random.Random(f'{seed}:heldout'),
                                    targets['heldout'], 'heldout', cap)
    development = defaultdict(list)
    in_heldout_groups = 0
    for name in DEVELOPMENT_FILES:
        for group, ids in clean[name].items():
            if group in heldout_groups:
                in_heldout_groups += len(ids)
            else:
                development[group].extend(ids)
    validation_groups, validation = _take(development, random.Random(f'{seed}:validation'),
                                          targets['validation'], 'validation', cap)
    remaining = {g: ids for g, ids in development.items() if g not in validation_groups}
    _, train = _take(remaining, random.Random(f'{seed}:train'), targets['train'], 'train', cap)
    if pilot > len(train):
        raise AuditError(f'pilot: need {pilot} questions, train has {len(train)}')
    pilot_ids = sorted(random.Random(f'{seed}:pilot').sample(train, pilot))

    clean_test = sum(len(v) for v in clean[HELDOUT_FILE].values())
    clean_development = sum(len(v) for v in development.values())
    exclusions = {
        'quarantined': len(entries),
        'private_test': sum(len(r) for n, r in datasets.items() if n not in pool_files),
        'heldout_group_train_dev': in_heldout_groups,
        'unused_test': clean_test - len(heldout),
        'unused_development': clean_development - len(validation) - len(train),
    }
    splits = {'train': train, 'validation': validation, 'heldout': heldout, 'pilot': pilot_ids}
    return splits, exclusions


def _dumps(obj):
    return (json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')


def run_audit(data_dir, seed, targets=TARGETS, pilot=PILOT, group_cap=GROUP_CAP):
    """Pure audit from a data directory to {output name: bytes}. Raises AuditError."""
    datasets, source = load_verified(data_dir)
    pool_files = [n for n in datasets if n in (*DEVELOPMENT_FILES, HELDOUT_FILE)]
    unlabeled = [n for n in pool_files if not _is_labeled(datasets[n])]
    if unlabeled:
        raise AuditError([f'{n}: records without labels; it cannot be in the labeled pool'
                          for n in unlabeled])
    entries = quarantine(datasets, pool_files)
    audit = profile(datasets, pool_files, entries)
    if group_cap < 1:
        raise AuditError('group_cap must be positive')
    splits, exclusions = build_splits(datasets, pool_files, entries, seed, targets, pilot, group_cap)
    manifest = {
        'rules_version': RULES_VERSION,
        'seed': seed,
        'source_commit': source['commit'],
        'source_sha256': source['sha256'],
        'group_key': GROUP_KEY_DOC,
        'group_cap': group_cap,
        'targets': dict(targets, pilot=pilot),
        'counts': {name: len(ids) for name, ids in splits.items()},
        'exclusions': exclusions,
        'splits': splits,
    }
    audit['splits'] = manifest['counts']
    quarantine_lines = ''.join(json.dumps(e, sort_keys=True, ensure_ascii=False) + '\n' for e in entries)
    return {'audit.json': _dumps(audit),
            'quarantine.jsonl': quarantine_lines.encode('utf-8'),
            'split_manifest.json': _dumps(manifest)}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.audit',
                                     description='Audit FinQA files and lock grouped splits.')
    parser.add_argument('--data', required=True, type=Path, help='directory with manifest.json')
    parser.add_argument('--out', required=True, type=Path, help='output directory')
    parser.add_argument('--seed', required=True, type=int)
    parser.add_argument('--heldout', type=int, default=TARGETS['heldout'])
    parser.add_argument('--validation', type=int, default=TARGETS['validation'])
    parser.add_argument('--train', type=int, default=TARGETS['train'])
    parser.add_argument('--pilot', type=int, default=PILOT)
    parser.add_argument('--group-cap', type=int, default=GROUP_CAP)
    args = parser.parse_args(argv)
    targets = {'heldout': args.heldout, 'validation': args.validation, 'train': args.train}
    if min(*targets.values(), args.pilot) < 1:
        parser.error('targets and pilot must be positive')

    try:
        files = run_audit(args.data, args.seed, targets, args.pilot, args.group_cap)
        write_dir(args.out, files)
    except AuditError as exc:
        for line in exc.errors[:20]:
            print(line, file=sys.stderr)
        return 1
    except (OutputError, OSError) as exc:
        print(str(exc) if isinstance(exc, OutputError) else f'output: write failed ({type(exc).__name__})',
              file=sys.stderr)
        return 1
    counts = json.loads(files['split_manifest.json'])['counts']
    quarantined = json.loads(files['audit.json'])['quarantine']['total']
    print(f"wrote {args.out}: train {counts['train']}, validation {counts['validation']}, "
          f"heldout {counts['heldout']}, pilot {counts['pilot']}; quarantined {quarantined}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
