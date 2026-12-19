"""Turn FinQA records into inference requests and separate grading keys.

    python -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview

Writes requests.jsonl, labels.jsonl and summary.json. The whole input is validated
before anything is written, and the output directory is swapped in only when complete.
Exit codes: 0 success, 1 invalid input or output problem, 2 usage error.
"""
import argparse
import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .outputs import OutputError, write_dir
from .review import TOLERANCE, review_records
from .schema import InputError, load_records, project_label, project_request, validate_records

SOURCE_KINDS = ('preview', 'finqa')  # reduced preview fixture, or an official FinQA split
OUTPUT_FILES = ('requests.jsonl', 'labels.jsonl', 'summary.json')
MAX_DIAGNOSTICS = 20


@dataclass(frozen=True)
class Outputs:
    requests: bytes
    labels: bytes
    summary: bytes

    def files(self):
        return dict(zip(OUTPUT_FILES, (self.requests, self.labels, self.summary)))


def _dumps(obj, **kwargs):
    try:
        return json.dumps(obj, ensure_ascii=False, allow_nan=False, **kwargs)
    except ValueError:
        raise InputError(['input: non-finite number (NaN/Infinity) in an output field']) from None


def _encode(text):
    try:
        return text.encode('utf-8')
    except UnicodeEncodeError:
        raise InputError(['input: text contains an unpaired Unicode surrogate']) from None


def _jsonl(rows):
    return _encode(''.join(_dumps(row, separators=(',', ':')) + '\n' for row in rows))


def prepare(raw, source_name, source_kind='preview'):
    """Pure transformation from source bytes to output bytes. Raises InputError."""
    if source_kind not in SOURCE_KINDS:
        raise ValueError(f'source_kind must be one of {SOURCE_KINDS}')
    records = load_records(raw)
    errors = validate_records(records)
    if errors:
        raise InputError(errors)
    summary = {
        'source_name': source_name,
        'source_sha256': hashlib.sha256(raw).hexdigest(),
        'source_kind': source_kind,
        'record_count': len(records),
        'unique_ids': len({r['id'] for r in records}),
        'answer_tolerance': str(TOLERANCE),
        'review': review_records(records),
    }
    return Outputs(
        requests=_jsonl(project_request(r) for r in records),
        labels=_jsonl(project_label(r) for r in records),
        summary=_encode(_dumps(summary, indent=2, sort_keys=True) + '\n'),
    )


def write_outputs(out_dir, outputs):
    """Write the three outputs atomically (see outputs.write_dir)."""
    write_dir(out_dir, outputs.files())


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='python -m src.agentroute.prepare',
        description='Split FinQA records into inference requests and grading keys.')
    parser.add_argument('--input', required=True, type=Path, help='FinQA JSON array')
    parser.add_argument('--out', required=True, type=Path, help='output directory')
    parser.add_argument('--source-kind', choices=SOURCE_KINDS, default='preview',
                        help='recorded in summary.json (default: preview)')
    args = parser.parse_args(argv)

    try:
        raw = args.input.read_bytes()
    except OSError as exc:
        print(f'input: cannot read {args.input} ({type(exc).__name__})', file=sys.stderr)
        return 1
    try:
        outputs = prepare(raw, args.input.name, args.source_kind)
    except InputError as exc:
        for line in exc.errors[:MAX_DIAGNOSTICS]:
            print(line, file=sys.stderr)
        hidden = len(exc.errors) - MAX_DIAGNOSTICS
        if hidden > 0:
            print(f'... {hidden} more errors', file=sys.stderr)
        return 1
    try:
        write_outputs(args.out, outputs)
    except (OutputError, OSError) as exc:
        message = str(exc) if isinstance(exc, OutputError) else f'output: write failed ({type(exc).__name__})'
        print(message, file=sys.stderr)
        return 1

    summary = json.loads(outputs.summary)
    review = summary['review']
    print(f"wrote {summary['record_count']} requests and {summary['record_count']} labels to {args.out} "
          f"(review: {len(review['answer_exe_mismatch'])} answer/exe_ans mismatch, "
          f"{len(review['unit_review'])} unit, {len(review['non_numeric_review'])} non-numeric)")
    return 0


if __name__ == '__main__':
    sys.exit(main())
