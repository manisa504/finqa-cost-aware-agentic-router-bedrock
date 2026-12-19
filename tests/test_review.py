"""00-D summary and review queues."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from _support import MISMATCH_IDS, PERCENT_IDS, PREVIEW, preview_bytes, run_cli
from src.agentroute.prepare import prepare
from src.agentroute.review import answers_disagree, classify_answer


class SummaryTests(unittest.TestCase):

    def setUp(self):
        self.raw = preview_bytes()
        self.summary = json.loads(prepare(self.raw, 'finqa_dev_preview.json').summary)

    def test_summary_fields(self):
        s = self.summary
        self.assertEqual(s['source_sha256'], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(s['source_name'], 'finqa_dev_preview.json')
        self.assertEqual(s['source_kind'], 'preview')
        self.assertEqual(s['record_count'], 8)
        self.assertEqual(s['unique_ids'], 8)

    def test_flags_etr_mismatch(self):
        self.assertEqual(self.summary['review']['answer_exe_mismatch'], MISMATCH_IDS)
        self.assertTrue(answers_disagree('18.6', 19.2))
        self.assertFalse(answers_disagree('127.40', 127.4))
        self.assertFalse(answers_disagree('688', 688))
        self.assertFalse(answers_disagree('-0.5', -0.5))
        # absolute tolerance boundary: 0.00001 passes, 0.000011 is flagged
        self.assertFalse(answers_disagree('1.00001', 1.0))
        self.assertTrue(answers_disagree('1.000011', 1.0))
        # a non-numeric exe_ans cannot confirm a numeric answer
        self.assertTrue(answers_disagree('1', 'yes'))
        self.assertTrue(answers_disagree('1', True))

    def test_percent_routed_to_unit_review(self):
        review = self.summary['review']
        self.assertEqual(review['unit_review'], PERCENT_IDS)
        self.assertFalse(set(review['unit_review']) & set(review['answer_exe_mismatch']))
        self.assertEqual(review['non_numeric_review'], [])
        self.assertEqual(classify_answer(' 93.5% '), 'percent')
        self.assertEqual(classify_answer('127.40'), 'plain')
        self.assertEqual(classify_answer('$ 1,200'), 'other')
        self.assertEqual(classify_answer('yes'), 'other')
        self.assertEqual(classify_answer(12), 'other')

    def test_source_never_modified(self):
        before = hashlib.sha256(PREVIEW.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            result = run_cli('--input', PREVIEW, '--out', Path(tmp) / 'preview')
            self.assertEqual(result.returncode, 0, result.stderr)
            labels = (Path(tmp) / 'preview' / 'labels.jsonl').read_text(encoding='utf-8')
        self.assertEqual(hashlib.sha256(PREVIEW.read_bytes()).hexdigest(), before)
        # flagged values are kept verbatim, never corrected
        self.assertIn('"answer":"3044%"', labels)
        self.assertIn('"answer":"18.6"', labels)


if __name__ == '__main__':
    unittest.main()
