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
