"""Rule-based grader exclusions, fixed from labels before any model output exists.

    python -m src.agentroute.exclusions --data data/finqa --splits data/splits/split_manifest.json --out data/grading
"""
import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from .audit import AuditError, load_verified
from .grader import GRADER_VERSION, AmbiguousLabel, make_gold
from .outputs import OutputError, write_dir

SCORED_SPLITS = ('train', 'validation', 'heldout')  # pilot is a subset of train
RULES = {
    'exe_ans_not_numeric': 'exe_ans is neither a finite number nor yes/no',
    'answer_not_numeric': 'answer string does not parse as one number',
    'percent_scale_inconsistent': 'neither exe_ans nor exe_ans x 100 agrees with the % answer '
                                  '(half unit or 1% relative)',
    'answer_exe_inconsistent': 'exe_ans disagrees with the plain answer (half unit or 1% relative)',
}


def records_by_id(datasets):
    return {r['id']: r for name in ('train.json', 'dev.json', 'test.json')
            for r in datasets.get(name, []) if isinstance(r, dict) and isinstance(r.get('id'), str)}


def load_split_context(data_dir, split_manifest_path):
    """Checksum-verified records plus the split manifest, which must match those files."""
    raw_manifest = Path(split_manifest_path).read_bytes()
    manifest = json.loads(raw_manifest)
    datasets, source = load_verified(data_dir)
    if manifest.get('source_sha256') != source['sha256']:
        raise AuditError('split manifest was built from different data files')
    return raw_manifest, manifest, records_by_id(datasets)


def run_exclusions(data_dir, split_manifest_path):
    raw_manifest, manifest, by_id = load_split_context(data_dir, split_manifest_path)
    excluded, counts = {}, {}
    for split in SCORED_SPLITS:
        reasons = Counter()
        for task_id in manifest['splits'][split]:
            qa = by_id[task_id]['qa']
            try:
                make_gold(qa['answer'], qa['exe_ans'])
            except AmbiguousLabel as exc:
                excluded[task_id] = exc.reason
                reasons[exc.reason] += 1
        total = sum(reasons.values())
        counts[split] = dict(sorted(reasons.items()), excluded=total,
                             scored=len(manifest['splits'][split]) - total)
    doc = {
        'grader_version': GRADER_VERSION,
        'split_manifest_sha256': hashlib.sha256(raw_manifest).hexdigest(),
        'rules': RULES,
        'counts': counts,
        'excluded': dict(sorted(excluded.items())),
    }
    blob = (json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + '\n').encode('utf-8')
    return {'grader_exclusions.json': blob}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.exclusions',
                                     description='Write rule-based grader exclusions for the locked splits.')
    parser.add_argument('--data', required=True, type=Path)
    parser.add_argument('--splits', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        files = run_exclusions(args.data, args.splits)
        write_dir(args.out, files)
    except AuditError as exc:
        print('\n'.join(exc.errors[:20]), file=sys.stderr)
        return 1
    except (OutputError, OSError, ValueError, KeyError) as exc:
        print(f'exclusions: {type(exc).__name__}: {exc}'[:200], file=sys.stderr)
        return 1
    counts = json.loads(files['grader_exclusions.json'])['counts']
    print('excluded ' + ', '.join(f"{s} {counts[s]['excluded']}/{counts[s]['excluded'] + counts[s]['scored']}"
                                   for s in SCORED_SPLITS))
    return 0


if __name__ == '__main__':
    sys.exit(main())
