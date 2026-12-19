"""01-A integrity, 01-B profile, 01-C quarantine."""
import json
import tempfile
import unittest
from pathlib import Path

from _support import (
    FINQA_DIR, HAVE_REAL_DATA, SMALL_PILOT, SMALL_TARGETS, make_record, split_fixture,
    write_dataset,
)
from src.agentroute.audit import AuditError, run_audit


def fixture_with(**overrides):
    files = split_fixture()
    files.update(overrides)
    return files


class IntegrityTests(unittest.TestCase):
    """01-A"""

    def test_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            out = run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
        audit = json.loads(out['audit.json'])
        files = {f['file']: f for f in audit['files']}
        self.assertEqual(files['train.json']['records'], 60)  # counted from data
        self.assertEqual(files['test.json']['records'], 20)
        self.assertTrue(all(f['sha256_matches_manifest'] for f in files.values()))
        self.assertFalse(files['private_test.json']['labeled'])
        self.assertTrue(files['dev.json']['labeled'])

    def test_rejects_tampered_and_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            (data / 'dev.json').write_bytes((data / 'dev.json').read_bytes() + b' ')
            with self.assertRaises(AuditError) as ctx:
                run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
            self.assertIn('dev.json: SHA-256 does not match manifest', str(ctx.exception))
            (data / 'dev.json').unlink()
            with self.assertRaises(AuditError) as ctx:
                run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
            self.assertIn('dev.json: missing', str(ctx.exception))

    @unittest.skipUnless(HAVE_REAL_DATA, 'real FinQA data not present in data/finqa')
    def test_integrity_real(self):
        audit = json.loads(RealData.outputs()['audit.json'])
        counts = {f['file']: f['records'] for f in audit['files']}
        self.assertEqual(counts, {'train.json': 6251, 'dev.json': 883, 'test.json': 1147,
                                  'private_test.json': 919})
        self.assertTrue(all(f['sha256_matches_manifest'] for f in audit['files']))


class RealData:
    _cache = None

    @classmethod
    def outputs(cls):
        if cls._cache is None:
            cls._cache = run_audit(FINQA_DIR, seed=20261219)
        return cls._cache


class ProfileTests(unittest.TestCase):
    """01-B"""

    @unittest.skipUnless(HAVE_REAL_DATA, 'real FinQA data not present in data/finqa')
    def test_profile_real(self):
        audit = json.loads(RealData.outputs()['audit.json'])
        ov = {(o['a'], o['b']): o for o in audit['overlap']}
        self.assertEqual(ov[('test.json', 'private_test.json')]['ids'], 726)
        self.assertEqual(ov[('test.json', 'private_test.json')]['pages'], 303)
        for pair, groups in {('train.json', 'dev.json'): 197, ('train.json', 'test.json'): 243,
                             ('dev.json', 'test.json'): 93}.items():
            self.assertEqual(ov[pair]['ids'], 0)
            self.assertEqual(ov[pair]['pages'], 0)
            self.assertEqual(ov[pair]['groups'], groups)
        self.assertEqual(audit['labeled_pool']['groups'], 799)
        self.assertEqual(audit['labeled_pool']['records'], 8281)
        self.assertEqual(audit['duplicate_page_questions'], 73)

    def test_repeated_ids(self):
        train = split_fixture()['train.json']
        train.append(dict(train[0]))
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', fixture_with(**{'train.json': train}))
            out = run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
        audit = json.loads(out['audit.json'])
        files = {f['file']: f for f in audit['files']}
        self.assertEqual(files['train.json']['repeated_ids'],
                         [{'id': train[0]['id'], 'row_keys': ['train.json:0', 'train.json:60']}])
        quarantined = [json.loads(x) for x in out['quarantine.jsonl'].decode().splitlines()]
        self.assertIn({'id': train[0]['id'], 'row_key': 'train.json:60', 'source_file': 'train.json',
                       'reasons': ['Q4_invalid_record']}, quarantined)


class QuarantineTests(unittest.TestCase):
    """01-C"""

    def test_quarantine_rules(self):
        bad_cell = make_record('X', 2015, 1, 4)
        bad_cell['table'][1][1] = 5
        extra = [
            make_record('X', 2015, 1, 0, answer='', exe_ans=3),                     # Q1
            make_record('X', 2015, 1, 1, answer='18.6', exe_ans=19.2),              # Q2
            make_record('X', 2015, 1, 2, answer='14.1', exe_ans=14.13),             # rounding only
            make_record('X', 2015, 2, 0, question='Same  Question?'),
            make_record('X', 2015, 2, 1, question=' same question? '),             # Q3
            bad_cell,                                                                # Q4
            make_record('X', 2015, 1, 5, answer='93.5%', exe_ans=0.935),            # percent kept
            make_record('X', 2015, 1, 6, answer='yes', exe_ans='yes'),              # yes/no kept
        ]
        files = split_fixture()
        files['train.json'] += extra
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', files)
            before = {p.name: p.read_bytes() for p in data.iterdir()}
            out = run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
            self.assertEqual({p.name: p.read_bytes() for p in data.iterdir()}, before)
        q = {json.loads(x)['id']: json.loads(x)['reasons']
             for x in out['quarantine.jsonl'].decode().splitlines()}
        self.assertEqual(q, {
            'X/2015/page_1.pdf-0': ['Q1_empty_answer'],
            'X/2015/page_1.pdf-1': ['Q2_answer_mismatch'],
            'X/2015/page_2.pdf-1': ['Q3_duplicate_question'],
            'X/2015/page_1.pdf-4': ['Q4_invalid_record'],
        })
        audit = json.loads(out['audit.json'])
        self.assertEqual(audit['quarantine'], {'Q1_empty_answer': 1, 'Q2_answer_mismatch': 1,
                                               'Q3_duplicate_question': 1, 'Q4_invalid_record': 1,
                                               'total': 4})


if __name__ == '__main__':
    unittest.main()
