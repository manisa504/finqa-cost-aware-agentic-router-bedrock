"""Retrieve original FinQA JSON data and validate integrity. Standard library only."""
import hashlib
import json
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'data' / 'finqa'
BASE = 'https://raw.githubusercontent.com/czyssrs/FinQA/main/dataset/'
EXPECTED = {'train': 6251, 'dev': 883, 'test': 1147}

def main():
    DEST.mkdir(parents=True, exist_ok=True)
    manifest = {'retrieved_utc': datetime.now(timezone.utc).isoformat(), 'files': []}
    seen = set()
    for split, expected in EXPECTED.items():
        name = f'{split}.json'
        url = BASE + name
        print(f'Downloading {name} ...', flush=True)
        req = urllib.request.Request(url, headers={'User-Agent': 'AgentRoute-FinQA/1.0'})
        with urllib.request.urlopen(req, timeout=180) as response:
            raw = response.read()
        records = json.loads(raw)
        if not isinstance(records, list) or len(records) != expected:
            raise ValueError(f'{name}: expected {expected} records')
        ids = set()
        for row in records:
            if not {'id','pre_text','post_text','table','qa'}.issubset(row) or not {'question','exe_ans'}.issubset(row['qa']):
                raise ValueError(f'{name}: invalid schema')
            if row['id'] in ids:
                raise ValueError(f'{name}: duplicate ID {row["id"]}')
            ids.add(row['id'])
        overlap = len(ids & seen)
        seen.update(ids)
        tmp = DEST / (name + '.tmp')
        tmp.write_bytes(raw)
        tmp.replace(DEST / name)
        manifest['files'].append({'file': name, 'source': url, 'records': len(records), 'sha256': hashlib.sha256(raw).hexdigest(), 'git_blob_sha1': hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest(), 'overlap_with_previous_splits': overlap})
        print(f'  Verified {len(records):,} records; cross-split ID overlaps: {overlap}')
    (DEST / 'manifest.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    print('Complete:', sum(x['records'] for x in manifest['files']), 'records')

if __name__ == '__main__':
    main()
