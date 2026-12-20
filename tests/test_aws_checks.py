"""07 live-check helpers that can be checked offline: masking and smoke request selection."""
import json
import tempfile
import unittest
from pathlib import Path

from src.agentroute.aws_checks import mask, smoke_requests


class HelperTests(unittest.TestCase):

    def test_mask_account_ids(self):
        self.assertEqual(mask('arn:aws:iam::123456781790:role/x'), 'arn:aws:iam::…1790:role/x')
        self.assertEqual(mask('task 1234'), 'task 1234')

    def test_smoke_requests_are_validation_only_without_labels(self):
        from test_bench import setup_data
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest, excl, _ = setup_data(tmp)
            splits = json.loads(Path(manifest).read_text())['splits']
            reqs = smoke_requests(data, manifest, excl, 10, 'tag')
            self.assertTrue(reqs)
            for sub, qa in reqs:
                self.assertEqual(set(sub), {'request_id', 'question', 'pre_text', 'table', 'post_text'})
                self.assertIn(sub['request_id'][len('tag-'):], splits['validation'])
                self.assertNotIn(sub['request_id'][len('tag-'):], splits['heldout'])
                self.assertIn('answer', qa)                       # labels stay local for grading


if __name__ == '__main__':
    unittest.main()
