"""00-E documentation: example request present, gold values absent."""
import json
import re
import unittest

from _support import ROOT, preview_records
from src.agentroute.schema import project_request

DOC = ROOT / 'docs' / '00-offline.md'
EXAMPLE_ID = 'V/2008/page_17.pdf-1'


class DocTests(unittest.TestCase):

    def setUp(self):
        self.text = DOC.read_text(encoding='utf-8')
        self.records = preview_records()

    def test_doc_example_has_no_gold(self):
        self.assertIn('leakage', self.text.lower())
        blocks = re.findall(r'```json\n(.*?)```', self.text, flags=re.S)
        examples = [json.loads(b) for b in blocks if EXAMPLE_ID in b]
        self.assertEqual(len(examples), 1)
        source = next(r for r in self.records if r['id'] == EXAMPLE_ID)
        self.assertEqual(examples[0], project_request(source))
        for rec in self.records:
            qa = rec['qa']
            for gold in (qa['answer'], str(qa['exe_ans']), qa['program']):
                with self.subTest(id=rec['id'], gold=gold):
                    self.assertNotIn(gold, self.text)


if __name__ == '__main__':
    unittest.main()
