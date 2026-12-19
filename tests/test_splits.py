"""01-D split invariants, 01-E manifest contents."""
import json
import tempfile
import unittest
from pathlib import Path

from _support import (
    FINQA_DIR, HAVE_REAL_DATA, SMALL_PILOT, SMALL_TARGETS, split_fixture, write_dataset,
)
from src.agentroute.audit import AuditError, group_key, run_audit


def check_invariants(test, manifest, sources, targets, pilot, quarantined):
    """sources: {id: (file, group)} for every record in every file."""
    s = manifest['splits']
    test.assertEqual({k: len(v) for k, v in s.items()},
                     {'train': targets['train'], 'validation': targets['validation'],
                      'heldout': targets['heldout'], 'pilot': pilot})
    groups = {name: {sources[i][1] for i in s[name]} for name in ('train', 'validation', 'heldout')}
    test.assertFalse(groups['train'] & groups['validation'])
    test.assertFalse(groups['train'] & groups['heldout'])
    test.assertFalse(groups['validation'] & groups['heldout'])
    test.assertTrue(all(sources[i][0] == 'test.json' for i in s['heldout']))
    test.assertTrue(all(sources[i][0] in ('train.json', 'dev.json')
                        for name in ('train', 'validation') for i in s[name]))
    test.assertTrue(set(s['pilot']) <= set(s['train']))
    used = set(s['train']) | set(s['validation']) | set(s['heldout'])
    test.assertFalse(used & quarantined)
    test.assertEqual(len(used), sum(targets.values()))
    for name, ids in s.items():
        test.assertEqual(ids, sorted(ids), name)
    cap = manifest['group_cap']
    for name in ('train', 'validation', 'heldout'):
        per_group = {}
        for i in s[name]:
            per_group[sources[i][1]] = per_group.get(sources[i][1], 0) + 1
        test.assertLessEqual(max(per_group.values()), cap, name)


def sources_of(files):
    return {r['id']: (name, group_key(r['filename']))
            for name, records in files.items() if name != 'private_test.json' for r in records}


class SplitTests(unittest.TestCase):
    """01-D"""

    def test_split_invariants_fixture(self):
        files = split_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', files)
            out = run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
        manifest = json.loads(out['split_manifest.json'])
        check_invariants(self, manifest, sources_of(files), SMALL_TARGETS, SMALL_PILOT, set())
        # train/dev records in held-out groups are excluded, and counted
        heldout_groups = {group_key(i.rsplit('-', 1)[0]) for i in manifest['splits']['heldout']}
        dev_ids = set(manifest['splits']['train']) | set(manifest['splits']['validation'])
        self.assertFalse({group_key(i.rsplit('-', 1)[0]) for i in dev_ids} & heldout_groups)
        self.assertEqual(manifest['exclusions']['heldout_group_train_dev'], 3 * len(heldout_groups))
        self.assertEqual(manifest['exclusions']['private_test'], 2)

    @unittest.skipUnless(HAVE_REAL_DATA, 'real FinQA data not present in data/finqa')
    def test_split_invariants_real(self):
        from test_audit import RealData
        out = RealData.outputs()
        files = {n: json.loads((FINQA_DIR / n).read_bytes()) for n in ('train.json', 'dev.json', 'test.json')}
        quarantined = {json.loads(x)['id'] for x in out['quarantine.jsonl'].decode().splitlines()}
        manifest = json.loads(out['split_manifest.json'])
        check_invariants(self, manifest, sources_of(files),
                         {'train': 1000, 'validation': 500, 'heldout': 500}, 50, quarantined)
        private = {r['id'] for r in json.loads((FINQA_DIR / 'private_test.json').read_bytes())}
        used = {i for ids in manifest['splits'].values() for i in ids}
        # private_test shares 726 IDs with test; those may appear only as official test records
        self.assertFalse((used - set(manifest['splits']['heldout'])) & private)

    def test_group_cap(self):
        """02-F: no company-year contributes more than group_cap questions to a split."""
        files = split_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', files)
            out = run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT, group_cap=2)
        manifest = json.loads(out['split_manifest.json'])
        self.assertEqual(manifest['group_cap'], 2)
        check_invariants(self, manifest, sources_of(files), SMALL_TARGETS, SMALL_PILOT, set())

    def test_insufficient_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            with self.assertRaises(AuditError) as ctx:
                run_audit(data, seed=1, targets={'heldout': 50, 'validation': 5, 'train': 10},
                          pilot=SMALL_PILOT)
        self.assertIn('heldout: need 50 clean questions, only 20 available', str(ctx.exception))

    def test_group_key(self):
        self.assertEqual(group_key('ETR/2011/page_341.pdf'), 'ETR/2011')
        self.assertEqual(group_key('BRK.B/2009/page_12.pdf'), 'BRK.B/2009')
        for bad in ('ETR/page_3.pdf', 'etr/2011/x.pdf', '../2011/page_1.pdf', 7):
            with self.subTest(bad=bad):
                self.assertIsNone(group_key(bad))


class ManifestTests(unittest.TestCase):
    """01-E"""

    def test_manifest_contents(self):
        files = split_fixture()
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', files, source_commit='abc123')
            out = run_audit(data, seed=7, targets=SMALL_TARGETS, pilot=SMALL_PILOT)
        m = json.loads(out['split_manifest.json'])
        self.assertEqual(m['seed'], 7)
        self.assertEqual(m['source_commit'], 'abc123')
        self.assertEqual(set(m['source_sha256']), set(files))
        self.assertEqual(m['rules_version'], '01.2')
        self.assertEqual(m['group_cap'], 20)
        self.assertEqual(m['group_key'], 'COMPANY/YYYY from filename COMPANY/YYYY/page_N.pdf')
        self.assertEqual(m['targets'], dict(SMALL_TARGETS, pilot=SMALL_PILOT))
        self.assertIn('quarantined', m['exclusions'])
        for name, blob in out.items():
            text = blob.decode('utf-8')
            for marker in ('QTEXT', 'CTXTEXT', 'PROGTEXT'):
                self.assertNotIn(marker, text, f'{marker} leaked into {name}')

    def test_seed_changes_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            a = json.loads(run_audit(data, seed=1, targets=SMALL_TARGETS, pilot=SMALL_PILOT)['split_manifest.json'])
            b = json.loads(run_audit(data, seed=2, targets=SMALL_TARGETS, pilot=SMALL_PILOT)['split_manifest.json'])
        self.assertNotEqual(a['splits'], b['splits'])


if __name__ == '__main__':
    unittest.main()
