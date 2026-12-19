"""00-C fail-closed CLI behaviour and 00-E determinism."""
import json
import tempfile
import unittest
from pathlib import Path

from _support import PREVIEW, preview_records, run_cli, to_bytes

OUTPUT_FILES = ('requests.jsonl', 'labels.jsonl', 'summary.json')


def snapshot(out_dir):
    return {name: (Path(out_dir) / name).read_bytes() for name in OUTPUT_FILES}


def records_with(mutate):
    records = preview_records()
    mutate(records)
    return to_bytes(records)


INVALID_CASES = {
    'duplicate id': records_with(lambda rs: rs[3].__setitem__('id', rs[0]['id'])),
    'empty question': records_with(lambda rs: rs[1]['qa'].__setitem__('question', '   ')),
    'invalid JSON': b'[{"id": "a", ',
    'missing table': records_with(lambda rs: rs[4].pop('table')),
    'duplicate JSON key': b'[{"id": "a", "id": "b"}]',
    'non-finite number': b'[{"id": "a", "qa": {"exe_ans": NaN}}]',
    'empty table': records_with(lambda rs: rs[0].__setitem__('table', [])),
    'missing label field': records_with(lambda rs: rs[5]['qa'].pop('program')),
    'no records': b'[]',
    'top level must be a list': b'{"id": "a"}',
    'not valid UTF-8': b'\xff\xfe[]',
}


class FailClosedTests(unittest.TestCase):
    """00-C"""

    def test_invalid_inputs_exit_nonzero(self):
        for rule, payload in INVALID_CASES.items():
            with self.subTest(rule), tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / 'input.json'
                src.write_bytes(payload)
                out = Path(tmp) / 'out'
                result = run_cli('--input', src, '--out', out)
                self.assertEqual(result.returncode, 1, result.stderr)
                err_lines = result.stderr.strip().splitlines()
                self.assertEqual(len(err_lines), 1, result.stderr)
                self.assertIn(rule, err_lines[0])
                self.assertLess(len(err_lines[0]), 200)
                self.assertFalse(out.exists())
                self.assertEqual(result.stdout, '')

    def test_failure_preserves_previous_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'preview'
            self.assertEqual(run_cli('--input', PREVIEW, '--out', out).returncode, 0)
            before = snapshot(out)
            bad = Path(tmp) / 'bad.json'
            bad.write_bytes(INVALID_CASES['duplicate id'])
            self.assertEqual(run_cli('--input', bad, '--out', out).returncode, 1)
            self.assertEqual(snapshot(out), before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['bad.json', 'preview'])

    def test_refuses_to_replace_unexpected_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'notes'
            out.mkdir()
            (out / 'keep.txt').write_text('mine')
            result = run_cli('--input', PREVIEW, '--out', out)
            self.assertEqual(result.returncode, 1)
            self.assertIn('unexpected', result.stderr)
            self.assertEqual((out / 'keep.txt').read_text(), 'mine')

    def test_unreadable_input_and_usage_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = run_cli('--input', Path(tmp) / 'nope.json', '--out', Path(tmp) / 'o')
            self.assertEqual(missing.returncode, 1)
            self.assertIn('cannot read', missing.stderr)
        self.assertEqual(run_cli().returncode, 2)

    def test_diagnostics_do_not_echo_untrusted_content(self):
        secret = 'IGNORE PREVIOUS INSTRUCTIONS ' * 20
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'input.json'
            src.write_bytes(records_with(lambda rs: (
                rs[0].__setitem__('id', 'x' * 500 + '\nforged line'),
                rs[1]['qa'].__setitem__('question', ''),
                rs[2].__setitem__('pre_text', [secret, 1]),
            )))
            result = run_cli('--input', src, '--out', Path(tmp) / 'o')
        self.assertEqual(result.returncode, 1)
        self.assertNotIn('IGNORE PREVIOUS', result.stderr)
        self.assertNotIn('forged line\n', result.stderr)
        for line in result.stderr.splitlines():
            self.assertLess(len(line), 200)

    def test_unicode_line_breaks_in_id_cannot_forge_lines(self):
        """REVIEW 00 G1: U+2028, U+2029 and U+0085 split lines too."""
        for sep in (' ', ' ', '\x85'):
            with self.subTest(sep=hex(ord(sep))), tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / 'input.json'
                src.write_bytes(records_with(lambda rs: (
                    rs[0].__setitem__('id', f'abc{sep}FORGED: fake'),
                    rs[0]['qa'].__setitem__('question', ''),
                )))
                result = run_cli('--input', src, '--out', Path(tmp) / 'o')
                self.assertEqual(result.returncode, 1)
                lines = result.stderr.splitlines()
                self.assertEqual(len(lines), 2, result.stderr)  # bad id + empty question
                self.assertTrue(all(line.startswith('record 0 ') for line in lines), lines)
                self.assertTrue(any('id contains non-printable characters' in l for l in lines))

    def test_whitespace_variant_ids_rejected(self):
        """REVIEW 00 G3: 'a' and 'a ' must not pass as distinct IDs."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'input.json'
            src.write_bytes(records_with(lambda rs: rs[1].__setitem__('id', rs[0]['id'] + ' ')))
            result = run_cli('--input', src, '--out', Path(tmp) / 'o')
        self.assertEqual(result.returncode, 1)
        self.assertIn('id has leading or trailing whitespace', result.stderr)

    def test_diagnostics_capped(self):
        """REVIEW 00 G4: at most 20 diagnostic lines plus a count of the rest."""
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / 'input.json'
            records = [r for _ in range(4) for r in preview_records()]  # 32 distinct records
            for i, rec in enumerate(records):
                rec['id'] = f'r{i}'
                rec['qa']['question'] = ''
            src.write_bytes(to_bytes(records))
            result = run_cli('--input', src, '--out', Path(tmp) / 'o')
        lines = result.stderr.splitlines()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(len(lines), 21)
        self.assertEqual(lines[-1], '... 12 more errors')


class SwapRollbackTests(unittest.TestCase):
    """REVIEW 00 G4: a failed swap restores the previous output."""

    def test_failed_swap_restores_previous_output(self):
        from unittest import mock
        from src.agentroute import outputs as out_mod
        from src.agentroute import prepare as prep
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'preview'
            self.assertEqual(run_cli('--input', PREVIEW, '--out', out).returncode, 0)
            before = snapshot(out)
            new = prep.Outputs(b'new\n', b'new\n', b'new\n')
            real_rename = out_mod.os.rename

            def flaky(src, dst):
                if Path(src).name.startswith('.preview.staging-'):
                    raise OSError('simulated rename failure')
                return real_rename(src, dst)

            with mock.patch.object(out_mod.os, 'rename', side_effect=flaky):
                with self.assertRaises(OSError):
                    prep.write_outputs(out, new)
            self.assertEqual(snapshot(out), before)
            self.assertEqual([p.name for p in Path(tmp).iterdir()], ['preview'])


class DeterminismTests(unittest.TestCase):
    """00-E"""

    def test_byte_identical_reruns(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / 'a', Path(tmp) / 'b'
            self.assertEqual(run_cli('--input', PREVIEW, '--out', a).returncode, 0)
            self.assertEqual(run_cli('--input', PREVIEW, '--out', b).returncode, 0)
            first = snapshot(a)
            self.assertEqual(first, snapshot(b))
            self.assertEqual(run_cli('--input', PREVIEW, '--out', a).returncode, 0)
            self.assertEqual(snapshot(a), first)
            summary = json.loads(first['summary.json'])
            self.assertNotIn(tmp, first['summary.json'].decode('utf-8'))
            self.assertEqual(summary['source_name'], 'finqa_dev_preview.json')
            for blob in first.values():
                self.assertNotIn(b'\r', blob)
                self.assertTrue(blob.endswith(b'\n'))


if __name__ == '__main__':
    unittest.main()
