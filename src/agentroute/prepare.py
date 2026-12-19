"""Turn FinQA records into inference requests and separate grading keys.

    python -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview

Writes requests.jsonl, labels.jsonl and summary.json. The whole input is validated
before anything is written, and the output directory is swapped in only when complete.
Exit codes: 0 success, 1 invalid input or output problem, 2 usage error.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .review import TOLERANCE, review_records
from .schema import InputError, load_records, project_label, project_request, validate_records

SOURCE_KIND = 'preview'  # the only source milestone 00 accepts; 01 adds official splits
OUTPUT_FILES = ('requests.jsonl', 'labels.jsonl', 'summary.json')
MAX_DIAGNOSTICS = 20


class OutputError(Exception):
    """The output directory cannot be written safely."""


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


def prepare(raw, source_name):
    """Pure transformation from source bytes to output bytes. Raises InputError."""
    records = load_records(raw)
    errors = validate_records(records)
    if errors:
        raise InputError(errors)
    summary = {
        'source_name': source_name,
        'source_sha256': hashlib.sha256(raw).hexdigest(),
        'source_kind': SOURCE_KIND,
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
    """Write into a staging directory beside out_dir, then swap it into place.

    An existing out_dir is replaced only if it holds nothing but our own output files,
    so a mistyped --out can never delete unrelated work.
    """
    out = Path(out_dir)
    if out.exists() or out.is_symlink():
        if out.is_symlink() or not out.is_dir():
            raise OutputError(f'output: {out} exists and is not a directory')
        unexpected = [p.name for p in out.iterdir() if p.name not in OUTPUT_FILES]
        if unexpected:
            raise OutputError(f'output: {out} contains unexpected files; refusing to replace it')
    out.parent.mkdir(parents=True, exist_ok=True)

    staging = Path(tempfile.mkdtemp(prefix=f'.{out.name}.staging-', dir=out.parent))
    retired = None
    try:
        os.chmod(staging, 0o755)
        for name, blob in outputs.files().items():
            with open(staging / name, 'wb') as handle:
                handle.write(blob)
                handle.flush()
                os.fsync(handle.fileno())
        if out.exists():
            # A non-empty directory cannot be replaced in one rename on POSIX:
            # move the old one aside, move the new one in, restore on failure.
            retired = out.parent / f'.{out.name}.retired-{staging.name.rsplit("-", 1)[-1]}'
            os.rename(out, retired)
            try:
                os.rename(staging, out)
            except OSError:
                os.rename(retired, out)
                retired = None
                raise
        else:
            os.rename(staging, out)
    finally:
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        if retired is not None and retired.exists():
            shutil.rmtree(retired, ignore_errors=True)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='python -m src.agentroute.prepare',
        description='Split FinQA records into inference requests and grading keys.')
    parser.add_argument('--input', required=True, type=Path, help='FinQA JSON array')
    parser.add_argument('--out', required=True, type=Path, help='output directory')
    args = parser.parse_args(argv)

    try:
        raw = args.input.read_bytes()
    except OSError as exc:
        print(f'input: cannot read {args.input} ({type(exc).__name__})', file=sys.stderr)
        return 1
    try:
        outputs = prepare(raw, args.input.name)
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
