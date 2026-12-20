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


class StaticSummaryTests(unittest.TestCase):

    def test_summary_html(self):
        html = dd.summary_html(dd.load_all(ROOT))
        for text in ('FAILED', 'G1', 'G2', 'G3', 'measured', 'replayed', 'estimated', 'pending', 'Not executed'):
            self.assertIn(text, html)
        self.assertNotIn('<script', html)


if __name__ == '__main__':
    unittest.main()
