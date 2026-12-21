"""08-G: handoff docs exist, and their key numbers equal what the committed run files say."""
import unittest

from _support import ROOT
from src.agentroute import dashboard_data as dd

DOCS = {name: ROOT / path for name, path in {
    'readme': 'README.md', 'card': 'docs/MODEL_CARD.md', 'reproduce': 'docs/REPRODUCE.md', 'runbook': 'docs/RUNBOOK.md'}.items()}


class HandoffDocTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.text = {k: p.read_text(encoding='utf-8') for k, p in DOCS.items()}
        cls.d = dd.load_all(ROOT)

    def expect(self, doc, *strings):
        for s in strings:
            with self.subTest(doc=doc, value=s):
                self.assertIn(s, self.text[doc])

    def test_gate_numbers(self):
        g = self.d['gates']['value']
        lo, hi = g['G1']['reduction_ci']
        g1 = [f"{g['G1']['reduction']:.1%}", f'{lo:.1%}', f'{hi:.1%}']
        g2 = [f"{abs(g['G2']['difference']) * 100:.2f} pp", f"{abs(g['G2']['ci'][0]) * 100:.2f}"]
        g3 = [f"{g['G3']['policy_p95_ms']:,.0f} ms", f"{g['G3']['premium_p95_ms']} ms"]
        for doc in ('readme', 'card'):
            self.expect(doc, *g1, *g2, *g3)
        self.expect('card', str(g['G2']['policy_accuracy']), str(g['G2']['premium_accuracy']))

    def test_model_and_live_numbers(self):
        acc = {(r['split'], r['model'].split('.')[-1].split('-v1')[0]): r['accuracy']
               for r in dd.model_summary(self.d['tasks']['value'])}
        held = [f"{acc[('heldout', m)]:.3f}" for m in ('nova-micro', 'nova-lite', 'nova-pro')]
        self.expect('readme', *held)
        self.expect('card', *held, *[f"{acc[('validation', m)]:.3f}" for m in ('nova-micro', 'nova-lite', 'nova-pro')])
        live = self.d['live']['value']
        pro, lite = live['final_models']['us.amazon.nova-pro-v1:0'], live['final_models']['us.amazon.nova-lite-v1:0']
        self.expect('readme', f'{pro} of {live["n"]}', f'{lite} to Lite')
        self.expect('card', f"{live['statuses']['answered']} answered", f"{live['statuses']['abstained']} abstained")
        self.expect('readme', f"${float(self.d['spend']['value']['total_usd']):.2f}")
        chosen = self.d['selection']['value']['chosen']
        self.expect('card', f"{chosen['accuracy']:.3f}", f"{chosen['vs_premium']['cost_ratio']:.3f}")

    def test_secondary_numbers(self):
        """REVIEW 08 G6: the remaining numbers in the docs, recomputed."""
        summary = {(r['split'], r['model'].split('.')[-1].split('-v1')[0]): r for r in dd.model_summary(self.d['tasks']['value'])}
        self.expect('card', *[f"{summary[('train', m)]['accuracy']:.3f}" for m in ('nova-micro', 'nova-lite', 'nova-pro')])
        self.expect('card', *[f"${float(summary[('heldout', m)]['cost_per_correct']):.6f}" for m in ('nova-micro', 'nova-lite', 'nova-pro')])
        live = self.d['live']['value']
        self.expect('card', f"{live['latency_over_2s']} of {live['n']} requests over 2 s")
        self.expect('card', f"{live['slow_gap_ms'] / 1000:.1f} s above the rest")   # measured median-to-median gap
        import json
        matrix = json.loads((ROOT / 'runs' / '06-heldout-matrix' / 'run.json').read_text())
        self.expect('card', f"{matrix['tasks_excluded']} ambiguous held-out labels")
        vs = self.d['selection']['value']['chosen']['vs_premium']
        lo, hi = vs['accuracy_diff_ci']
        self.expect('card', f"{vs['accuracy_diff'] * 100:.1f} pp".replace('-', '−'), f"CI {lo * 100:.1f} to {hi * 100:.1f}".replace('-', '−'))
        lite = self.d['gates']['value']['secondary']['single_models_replayed']['us.amazon.nova-lite-v1:0']['accuracy']
        self.expect('card', f'{lite:.3f} replayed')
        runs = self.d['spend']['value']['runs']
        dev = float(runs['03-dev-train']) + float(runs['03-dev-validation'])
        held = float(runs['06-heldout-matrix']) + float(runs['06-heldout-live'])
        self.expect('reproduce', f'${dev:.2f}', f'${held:.2f}')

    def test_savings_ceiling(self):
        c = dd.savings_ceiling(self.d['tasks']['value'])
        for doc in ('readme', 'card'):
            self.expect(doc, f"{c['reduction']:.0%}", f"{c['cheaper_model_correct']} of {c['solvable']}")

    def test_architecture_diagrams(self):
        import re
        refs = re.findall(r'\]\((docs/architecture/[^)]+\.png)\)', self.text['readme'])
        self.assertGreaterEqual(len(refs), 6)
        for ref in refs:
            with self.subTest(ref=ref):
                self.assertTrue((ROOT / ref).is_file())
                self.assertTrue((ROOT / ref).with_suffix('.drawio').is_file())

    def test_charts_match_data(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('make_charts', ROOT / 'docs' / 'charts' / 'make_charts.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name, svg in mod.build().items():
            with self.subTest(chart=name):
                self.assertEqual((ROOT / 'docs' / 'charts' / f'{name}.svg').read_text(encoding='utf-8'), svg)
                self.assertIn(f'docs/charts/{name}.svg', self.text['readme'])

    def test_price_ratio(self):
        held = {r['model']: r for r in dd.model_summary(self.d['tasks']['value']) if r['split'] == 'heldout'}
        ratio = float(held['us.amazon.nova-pro-v1:0']['cost_per_correct']) / float(held['us.amazon.nova-lite-v1:0']['cost_per_correct'])
        self.expect('readme', f'about {ratio:.0f} times as much per correct answer')

    def test_site_matches_data(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_site', ROOT / 'docs' / 'site' / 'build_site.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertEqual((ROOT / 'docs' / 'index.html').read_text(encoding='utf-8'), mod.page(mod.facts()))
        for ref in ('media/agentroute-explainer.mp4', 'media/explainer-poster.png'):
            self.assertTrue((ROOT / 'docs' / ref).is_file())

    def test_calibration_numbers(self):
        for info in self.d['calibration']['value'].values():
            self.expect('card', f"{info['learner_metrics']['brier_fold_mean']:.4f}", f"{info['baseline']['brier']:.4f}")

    def test_not_executed_and_honesty(self):
        for word in ('Claude', 'SageMaker', 'Production', 'SEC', 'Billing reconciliation'):
            self.expect('card', word)
        self.expect('readme', 'pending', 'hindsight', 'runs/06/report.md')
        self.expect('card', 'Limitations', '**Not intended**')
        self.expect('runbook', 'torn down', 'teardown', 'gated')
        self.expect('reproduce', 'fresh_check.sh', 'skip', 'approval')


if __name__ == '__main__':
    unittest.main()
