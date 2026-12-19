"""Inspect local FinQA data without requiring cloud access or third-party packages."""
import json
from pathlib import Path
from statistics import median

root = Path(__file__).resolve().parents[1] / 'data'
paths = [root/'finqa'/f'{s}.json' for s in ['train','dev','test']]
if not all(p.exists() for p in paths):
    print('Full dataset unavailable or incomplete; inspecting reduced preview only.')
    paths = [root/'sample'/'finqa_dev_preview.json']
for path in paths:
    records = json.loads(path.read_text(encoding='utf-8'))
    assert len({r['id'] for r in records}) == len(records)
    qwords = [len(r['qa']['question'].split()) for r in records]
    cells = [sum(len(row) for row in r['table']) for r in records]
    print(json.dumps({'file':path.name,'records':len(records),'median_question_words':median(qwords),'median_table_cells':median(cells),'example_id':records[0]['id']},indent=2))
