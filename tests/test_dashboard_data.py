"""08-A to 08-D: the dashboard data layer reads committed runs only and reproduces the committed reports."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from _support import ROOT
from src.agentroute import dashboard_data as dd

PRO, LITE, MICRO = 'us.amazon.nova-pro-v1:0', 'us.amazon.nova-lite-v1:0', 'us.amazon.nova-micro-v1:0'


class LoadTests(unittest.TestCase):
    """08-A"""

    @classmethod
    def setUpClass(cls):
        cls.d = dd.load_all(ROOT)

    def test_counts_match_run_json(self):
        tasks = self.d['tasks']['value']
        by_split = {}
        for r in tasks:
            by_split[r['split']] = by_split.get(r['split'], 0) + 1
        self.assertEqual(by_split, {'train': 946 * 3, 'validation': 482 * 3, 'heldout': 477 * 3})
        self.assertEqual(len(self.d['live']['value']['rows']), 477)

    def test_every_section_has_source_and_kind(self):
        for name, section in self.d.items():
            with self.subTest(name):
                self.assertIn('source', section)
                self.assertIn(section['kind'], ('measured', 'replayed', 'estimated', 'mixed', 'status'))

    def test_task_rows_have_no_labels_or_text(self):
        row = self.d['tasks']['value'][0]
        self.assertEqual(set(row), {'split', 'task_id', 'model', 'outcome', 'correct', 'strict_correct', 'cost_usd',
                                    'latency_ms', 'declared_unit', 'company_year'})


class ReportParityTests(unittest.TestCase):
    """08-B: headline numbers equal the committed reports exactly."""

    @classmethod
    def setUpClass(cls):
        cls.d = dd.load_all(ROOT)

    def test_matches_reports(self):
        g = self.d['gates']['value']
        self.assertEqual((g['verdict'], g['G1']['reduction'], g['G2']['difference'], g['G3']['policy_p95_ms'],
                          g['G3']['premium_p95_ms']), ('failed', 0.02106, -0.0020964361, 3044.0, 840))
        summary = {(r['split'], r['model']): r for r in dd.model_summary(self.d['tasks']['value'])}
        self.assertEqual(summary[('validation', PRO)]['correct'], 336)
        self.assertEqual(summary[('validation', LITE)]['correct'], 254)
        self.assertEqual(summary[('validation', MICRO)]['correct'], 146)
        self.assertEqual(summary[('train', PRO)]['correct'], 630)
        self.assertAlmostEqual(summary[('heldout', PRO)]['accuracy'], 0.672956, places=6)
        sel = self.d['selection']['value']
        self.assertEqual(sel['chosen']['name'], 'learned(0.75)')
        self.assertEqual(sel['chosen']['accuracy'], 0.6887966805)
        self.assertEqual(len(sel['candidates']), 32)
        live = self.d['live']['value']
        self.assertEqual(live['statuses'], {'abstained': 11, 'answered': 466})
        self.assertEqual(live['final_models'], {PRO: 463, LITE: 14})

    def test_spend_is_estimated_and_billing_pending(self):
        spend = self.d['spend']
        self.assertEqual(spend['kind'], 'estimated')
        self.assertIn('06-heldout-matrix', spend['value']['runs'])
        self.assertEqual(self.d['billing']['value']['status'], 'pending')


class MissingTests(unittest.TestCase):
    """08-C"""

    def test_missing_and_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            d = dd.load_all(root)
            for name in ('tasks', 'live', 'gates', 'selection', 'calibration', 'ops'):
                with self.subTest(name):
                    self.assertIsNone(d[name]['value'])
                    self.assertIn('not available', d[name]['note'])
            run = root / 'runs' / '06-heldout-live'
            run.mkdir(parents=True)
            shutil.copy(ROOT / 'runs' / '06-heldout-live' / 'run.json', run / 'run.json')
            (run / 'live.jsonl').write_text('{"request_id": "x"}\n')                 # a row without its fields
            with self.assertRaises(dd.DataError):
                dd.load_all(root)
            (run / 'live.jsonl').write_text('{"request_id": \n')                     # a corrupt line (REVIEW 08 G5)
            with self.assertRaisesRegex(dd.DataError, 'live.jsonl'):
                dd.load_all(root)


class SliceTests(unittest.TestCase):
    """08-D"""

    def test_slices(self):
        tasks = dd.load_all(ROOT)['tasks']['value']
        s = dd.slices(tasks, 'heldout')
        for name in ('outcome', 'declared_unit', 'coverage', 'company_year'):
            self.assertIn(name, s)
        self.assertTrue(s['descriptive_only'])
        cov = {r['key']: r['n'] for r in s['coverage']}
        self.assertEqual(sum(cov.values()), 477)                     # each task once: how many of 3 models got it
        for rows in (s['declared_unit'], s['company_year']):
            for r in rows:
                self.assertIn('n', r)
                self.assertEqual(r['small'], r['n'] < 20)


HAVE_RAW = (ROOT / 'data' / 'finqa' / 'train.json').exists()


class ComputedProseTests(unittest.TestCase):
    """REVIEW 08 G1: headline prose is built from the data, never typed in."""

    def test_headline(self):
        d = dd.load_all(ROOT)
        h = dd.headline(d)
        g = d['gates']['value']
        self.assertIn(f"{g['G1']['reduction']:.1%}", h['cost'])
        self.assertIn(f"{d['gates']['value']['G1']['reduction']:.1%}", h['cost'])
        c = dd.savings_ceiling(d['tasks']['value'])
        self.assertIn(f"{c['reduction']:.0%}", h['ceiling'])
        self.assertIn(f"{c['cheaper_model_correct']} of {c['solvable']}", h['ceiling'])
        self.assertEqual(h['cost_gate'], 0.30)                         # from study.COST_GATE, not a literal
        self.assertIn('463 of 477', h['routing'])
        live = d['live']['value']
        self.assertGreater(live['slow_gap_ms'], 1500)                  # measured gap between the two latency groups
        self.assertIn(f"{live['slow_gap_ms'] / 1000:.1f} s", h['latency'])

    def test_no_typed_numbers_in_prose(self):
        import re
        for path in (ROOT / 'app' / 'dashboard.py', ROOT / 'src' / 'agentroute' / 'demo.py',
                     ROOT / 'src' / 'agentroute' / 'dashboard_data.py'):
            text = path.read_text()
            strings = re.findall(r"'[^'\n]*'|\"[^\"\n]*\"", text)
            # '95% bound' / '95% CI' names the interval level (a method setting), not a result
            label = re.compile(r"95% (?:bound|CI)")
            for literal in [x for x in strings if re.search(r"(?<![.:{\w])\d+(?:\.\d+)?\s?(?:%|s\b|ms\b)", label.sub('', x))]:
                with self.subTest(path=path.name, literal=literal):
                    self.fail(f'typed number in prose: {literal}')


class RawSliceTests(unittest.TestCase):
    """REVIEW 08 G2: slices that need raw FinQA appear only when it is present; validator slice from live rows."""

    def test_validator_slice(self):
        d = dd.load_all(ROOT)
        v = dd.live_slices(d['live']['value']['rows'])
        self.assertEqual(sum(r['n'] for r in v['status_confidence']), 477)
        self.assertTrue(v['descriptive_only'])

    def test_without_raw(self):
        tasks = dd.load_all(ROOT)['tasks']['value']
        s = dd.slices(tasks, 'heldout', records=None)
        self.assertNotIn('evidence', s)
        self.assertIn('raw FinQA', s['raw_slices'])

    @unittest.skipUnless(HAVE_RAW, 'real FinQA data not present in data/finqa')
    def test_with_raw(self):
        tasks = dd.load_all(ROOT)['tasks']['value']
        s = dd.slices(tasks, 'heldout', records=dd.raw_records(ROOT))
        for name in ('evidence', 'answer_type', 'question_length'):
            self.assertIn(name, s)
            self.assertEqual(sum(r['n'] for r in s[name]), 477 * 3)
        self.assertEqual({r['key'][1] for r in s['answer_type']} <= {'percent', 'number', 'yes/no', 'other'}, True)


class StaticSummaryTests(unittest.TestCase):

    def test_summary_html(self):
        html = dd.summary_html(dd.load_all(ROOT))
        for text in ('Held-out results', 'Cost per correct', 'Accuracy difference', 'p95 latency', 'measured', 'replayed', 'estimated', 'pending', 'Not executed'):
            self.assertIn(text, html)
        self.assertNotIn('<script', html)


if __name__ == '__main__':
    unittest.main()
