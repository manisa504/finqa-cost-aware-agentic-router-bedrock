"""Shared test helpers. Fixtures are copied in memory; the preview file is never edited."""
import copy
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / 'data' / 'sample' / 'finqa_dev_preview.json'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

PERCENT_IDS = [
    'C/2017/page_328.pdf-1',
    'DVN/2007/page_58.pdf-2',
    'ETR/2004/page_213.pdf-2',
    'JPM/2008/page_85.pdf-3',
    'PNC/2013/page_207.pdf-1',
]
MISMATCH_IDS = ['ETR/2011/page_341.pdf-3']


def preview_bytes():
    return PREVIEW.read_bytes()


def preview_records():
    return copy.deepcopy(json.loads(preview_bytes()))


def to_bytes(records):
    return json.dumps(records).encode('utf-8')


def run_cli(*args):
    return subprocess.run(
        [sys.executable, '-m', 'src.agentroute.prepare', *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, timeout=60,
    )


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding='utf-8').splitlines()]


# ---- Milestone 01 fixtures: small synthetic datasets for unit tests only ----
import hashlib

FINQA_DIR = ROOT / 'data' / 'finqa'
HAVE_REAL_DATA = all((FINQA_DIR / f'{s}.json').exists() for s in ('train', 'dev', 'test', 'private_test'))


def make_record(company, year, page, n, question=None, answer='7', exe_ans=7, labels=True):
    filename = f'{company}/{year}/page_{page}.pdf'
    rid = f'{filename}-{n}'
    rec = {
        'id': rid, 'filename': filename,
        'pre_text': ['CTXTEXT before'], 'table': [['item', 'value'], ['x', '1']], 'post_text': [],
        'qa': {'question': question or f'QTEXT {company} {year} {page} {n}'},
    }
    if labels:
        rec['qa'].update(answer=answer, exe_ans=exe_ans, program='PROGTEXT add(1, 0)')
    return rec


def write_dataset(directory, files, source_commit='fixture'):
    """Write {name: records} as JSON files plus a manifest.json with SHA-256s."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for name, records in files.items():
        raw = json.dumps(records).encode('utf-8')
        (directory / name).write_bytes(raw)
        entries.append({'file': name, 'records': len(records),
                        'sha256': hashlib.sha256(raw).hexdigest()})
    (directory / 'manifest.json').write_text(
        json.dumps({'source_commit': source_commit, 'files': entries}), encoding='utf-8')
    return directory


def split_fixture():
    """Groups shared by test and train (S*), train-only (R*), dev-only (V*), unlabeled private_test."""
    train, dev, test = [], [], []
    for c in range(10):
        test += [make_record(f'S{c}', 2010, 1, n) for n in range(2)]
        train += [make_record(f'S{c}', 2010, 2, n) for n in range(3)]
    for c in range(10):
        train += [make_record(f'R{c}', 2011, 1, n) for n in range(3)]
    for c in range(5):
        dev += [make_record(f'V{c}', 2012, 1, n) for n in range(3)]
    private = [make_record('S0', 2010, 1, n, labels=False) for n in range(2)]
    return {'train.json': train, 'dev.json': dev, 'test.json': test, 'private_test.json': private}


SMALL_TARGETS = {'heldout': 5, 'validation': 5, 'train': 10}
SMALL_PILOT = 3


def run_module(module, *args):
    return subprocess.run(
        [sys.executable, '-m', module, *map(str, args)],
        cwd=ROOT, capture_output=True, text=True, timeout=300,
    )
