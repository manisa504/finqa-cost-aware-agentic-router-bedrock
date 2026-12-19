"""02-C rule-based label exclusions, fixed before any model output."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from _support import (
    FINQA_DIR, HAVE_REAL_DATA, ROOT, SMALL_PILOT, SMALL_TARGETS, make_record, split_fixture,
    write_dataset,
)
from src.agentroute.audit import run_audit
from src.agentroute.exclusions import run_exclusions


def fixture_with_ambiguous():
    files = split_fixture()
    # replace three train records (in the R groups) with labels the grader cannot trust
    train = files['train.json']
    train[30] = make_record('R0', 2011, 1, 0, answer='50%', exe_ans=0.3)
    train[31] = make_record('R0', 2011, 1, 1, answer='[22] : text', exe_ans=4)
    train[32] = make_record('R0', 2011, 1, 2, answer='5', exe_ans='maybe')
    return files


def build(tmp, files):
    data = write_dataset(Path(tmp) / 'd', files)
    splits = Path(tmp) / 'splits'
    splits.mkdir()
    out = run_audit(data, seed=1, targets={'heldout': 5, 'validation': 5, 'train': 55}, pilot=SMALL_PILOT)
    (splits / 'split_manifest.json').write_bytes(out['split_manifest.json'])
    return data, splits / 'split_manifest.json'


class ExclusionTests(unittest.TestCase):

    def test_rule_based_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            data, manifest = build(tmp, fixture_with_ambiguous())
            first = run_exclusions(data, manifest)['grader_exclusions.json']
            second = run_exclusions(data, manifest)['grader_exclusions.json']
            split_manifest_bytes = manifest.read_bytes()
            manifest_sha = hashlib.sha256(split_manifest_bytes).hexdigest()
        self.assertEqual(first, second)
        doc = json.loads(first)
        self.assertEqual(doc['split_manifest_sha256'], manifest_sha)
        ambiguous = {
            'R0/2011/page_1.pdf-0': 'percent_scale_inconsistent',
            'R0/2011/page_1.pdf-1': 'answer_not_numeric',
            'R0/2011/page_1.pdf-2': 'exe_ans_not_numeric',
        }
        splits = json.loads(split_manifest_bytes)['splits']
        in_splits = {i for name in ('train', 'validation', 'heldout') for i in splits[name]}
        expected = {i: r for i, r in ambiguous.items() if i in in_splits}
        self.assertGreaterEqual(len(expected), 1)  # seed 1 puts R0 in a split; deterministic
        self.assertEqual(doc['excluded'], expected)
        for name in ('train', 'validation', 'heldout'):
            n_excl = sum(i in splits[name] for i in expected)
            self.assertEqual(doc['counts'][name]['excluded'], n_excl)
            self.assertEqual(doc['counts'][name]['scored'], len(splits[name]) - n_excl)
        self.assertIn('grader_version', doc)
        for marker in ('QTEXT', 'CTXTEXT', 'PROGTEXT', '[22]'):
            self.assertNotIn(marker, first.decode())

    @unittest.skipUnless(HAVE_REAL_DATA, 'real FinQA data not present in data/finqa')
    def test_committed_file_matches_rules(self):
        committed = (ROOT / 'data' / 'grading' / 'grader_exclusions.json').read_bytes()
        regenerated = run_exclusions(FINQA_DIR, ROOT / 'data' / 'splits' / 'split_manifest.json')
        self.assertEqual(regenerated['grader_exclusions.json'], committed)


if __name__ == '__main__':
    unittest.main()
