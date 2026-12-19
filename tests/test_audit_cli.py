"""01-A CLI failure behaviour and 01-E determinism; 01-F prepare --source-kind."""
import json
import tempfile
import unittest
from pathlib import Path

from _support import PREVIEW, run_cli, run_module, split_fixture, write_dataset

AUDIT = 'src.agentroute.audit'
SMALL = ('--heldout', 5, '--validation', 5, '--train', 10, '--pilot', 3)
OUTPUTS = ('audit.json', 'quarantine.jsonl', 'split_manifest.json')


class AuditCliTests(unittest.TestCase):

    def test_checksum_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            (data / 'test.json').write_bytes(b'[]')
            out = Path(tmp) / 'splits'
            r = run_module(AUDIT, '--data', data, '--out', out, '--seed', 1, *SMALL)
            self.assertEqual(r.returncode, 1)
            self.assertEqual(r.stderr.strip(), 'test.json: SHA-256 does not match manifest')
            self.assertFalse(out.exists())

    def test_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = write_dataset(Path(tmp) / 'd', split_fixture())
            runs = []
            for name in ('a', 'b'):
                out = Path(tmp) / name
                r = run_module(AUDIT, '--data', data, '--out', out, '--seed', 1, *SMALL)
                self.assertEqual(r.returncode, 0, r.stderr)
                runs.append({f: (out / f).read_bytes() for f in OUTPUTS})
            self.assertEqual(runs[0], runs[1])
            self.assertNotIn(tmp, json.dumps({k: v.decode() for k, v in runs[0].items()}))

    def test_usage(self):
        self.assertEqual(run_module(AUDIT).returncode, 2)


class SourceKindTests(unittest.TestCase):
    """01-F (REVIEW 00 G2)"""

    def test_source_kind(self):
        with tempfile.TemporaryDirectory() as tmp:
            default = Path(tmp) / 'p'
            self.assertEqual(run_cli('--input', PREVIEW, '--out', default).returncode, 0)
            self.assertEqual(json.loads((default / 'summary.json').read_bytes())['source_kind'], 'preview')
            finqa = Path(tmp) / 'f'
            self.assertEqual(run_cli('--input', PREVIEW, '--out', finqa, '--source-kind', 'finqa').returncode, 0)
            self.assertEqual(json.loads((finqa / 'summary.json').read_bytes())['source_kind'], 'finqa')
            bad = run_cli('--input', PREVIEW, '--out', Path(tmp) / 'x', '--source-kind', 'other')
            self.assertEqual(bad.returncode, 2)


if __name__ == '__main__':
    unittest.main()
