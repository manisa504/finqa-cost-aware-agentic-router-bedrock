import json
import unittest
from pathlib import Path

class Starter(unittest.TestCase):
    def test_preview(self):
        rows = json.loads((Path(__file__).resolve().parents[1] / 'data/sample/finqa_dev_preview.json').read_text())
        self.assertEqual(len(rows), 8)
        self.assertEqual(len({r['id'] for r in rows}), 8)
        for r in rows:
            self.assertTrue(r['qa']['question'].strip())
            self.assertTrue(r['table'])
