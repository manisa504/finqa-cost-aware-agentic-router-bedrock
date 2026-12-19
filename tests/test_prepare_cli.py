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
