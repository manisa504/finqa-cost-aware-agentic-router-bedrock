"""04-A pre-call features: allowlisted inputs only, finite on edge cases."""
import copy
import math
import unittest

from _support import preview_records
from src.agentroute.features import FEATURE_GROUPS, FEATURE_NAMES, FEATURE_VERSION, extract, schema
from src.agentroute.schema import project_request


class FeatureTests(unittest.TestCase):

    def test_no_leakage(self):
        for rec in preview_records():
            base = extract(project_request(rec))
            altered = copy.deepcopy(rec)
            altered['id'] = 'ZZZ/1999/page_1.pdf-9'
            altered['filename'] = 'ZZZ/1999/page_1.pdf'
            altered['qa'].update(answer='12345%', exe_ans=-1.5, program='subtract(9, 9)',
                                 gold_inds={'x': 'SENTINEL 42%'}, ann_text_rows=[1, 2])
            altered['model_input'] = 'SENTINEL'
            altered['extra'] = {'correct': True, 'latency_ms': 5}
            self.assertEqual(extract(project_request(altered)), base, rec['id'])
            self.assertEqual(list(base), list(FEATURE_NAMES))

    def test_schema_matches_allowlist(self):
        s = schema()
        self.assertEqual(s['version'], FEATURE_VERSION)
        self.assertEqual(s['names'], list(FEATURE_NAMES))
        self.assertEqual(sorted(n for g in FEATURE_GROUPS.values() for n in g), sorted(FEATURE_NAMES))
        for banned in ('id', 'company', 'year', 'answer', 'exe_ans', 'program', 'correct', 'latency', 'tokens'):
            self.assertFalse([n for n in FEATURE_NAMES if n == banned or n.startswith(banned + '_')], banned)
        self.assertEqual(len(s['sha256']), 64)

    def test_edge_cases(self):
        cases = [
            {'id': 'a', 'question': 'is it?', 'pre_text': [], 'table': [['x']], 'post_text': []},
            {'id': 'b', 'question': '', 'pre_text': [''], 'table': [['', ''], ['n/a', '—']], 'post_text': ['']},
            {'id': 'c', 'question': 'What was the percent change from 2008 to 2009 in $1,234.5?',
             'pre_text': ['Revenue grew. Costs fell.'], 'table': [['', '2009', '2008'], ['rev', '$ 1,234.5', '(12)']],
             'post_text': ['Done.']},
        ]
        for req in cases:
            vec = extract(req)
            self.assertTrue(all(isinstance(v, (int, float)) and math.isfinite(v) for v in vec.values()), req['id'])
        c = extract(cases[2])
        self.assertEqual(c['kw_percent'], 1)
        self.assertEqual(c['kw_change'], 1)
        self.assertEqual(c['first_what'], 1)
        self.assertEqual(c['q_years'], 2)
        self.assertEqual(c['table_rows'], 2)
        self.assertEqual(c['table_cols'], 3)
        self.assertAlmostEqual(c['table_numeric_frac'], 4 / 6)
        self.assertEqual(extract(cases[0])['first_is'], 1)


if __name__ == '__main__':
    unittest.main()
