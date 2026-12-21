"""AgentRoute dashboard (08). Draws only: every number comes from src/agentroute/dashboard_data.py.

    .venv/bin/streamlit run app/dashboard.py
"""
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agentroute import dashboard_data as dd  # noqa: E402

PAGES = ('Overview', 'Cost and quality', 'Calibration', 'Latency', 'Coverage and failure slices', 'Operations')


@st.cache_data
def data():
    return dd.load_all(ROOT)


@st.cache_resource
def raw_records():
    return dd.raw_records(ROOT)


def short(model):
    return model.replace('us.amazon.', '').replace('-v1:0', '') if isinstance(model, str) else model


def source(section):
    st.caption(f"{section['kind']} · source: {section['source']}" + (f" · {section['note']}" if section['note'] else ''))


def missing(section):
    if section['value'] is None:
        st.warning(section['note'])
        return True
    return False


def overview(d):
    st.header('Held-out verdict')
    g = d['gates']
    if missing(g):
        return
    v = g['value']
    h = dd.headline(d)
    st.subheader(f"{v['verdict'].upper()} (failed gates: {', '.join(v['failed']) or 'none'})")
    cols = st.columns(3)
    cols[0].metric('G1 cost per success reduction (replayed)', f"{v['G1']['reduction']:.1%}",
                   f"needs ≥ {h['cost_gate']:.0%}", delta_color='off')
    cols[1].metric('G2 accuracy difference (replayed)', f"{v['G2']['difference'] * 100:+.2f} pp",
                   f"lower 95% bound {v['G2']['ci'][0] * 100:.2f} pp (needs > {h['accuracy_floor'] * 100:.0f})", delta_color='off')
    cols[2].metric('G3 live p95 (measured)', f"{v['G3']['policy_p95_ms']:.0f} ms",
                   f"Pro p95 {v['G3']['premium_p95_ms']} ms (needs ≤ {h['latency_ratio']}×)", delta_color='off')
    source(g)
    st.markdown(f"{h['cost']} {h.get('routing', '')} {h.get('ceiling', '')}")
    st.subheader('Spend')
    s = d['spend']['value']
    st.write(f"Estimated total **${float(s['total_usd']):.2f}** (list price from logged tokens). "
             f"Billing: **{d['billing']['value']['status']}**.")
    st.dataframe(pd.DataFrame([{'run': k, 'estimated_usd': v} for k, v in s['runs'].items()]), hide_index=True)
    source(d['spend'])
    st.subheader('Not executed')
    st.table(pd.DataFrame(d['not_executed']['value'], columns=['item', 'status']))
    source(d['not_executed'])


def cost_quality(d):
    st.header('Cost and quality')
    if missing(d['tasks']):
        return
    df = pd.DataFrame(dd.model_summary(d['tasks']['value']))
    df['model'] = df['model'].map(short)
    split = st.selectbox('Split', ['validation', 'heldout', 'train'])
    view = df[df['split'] == split][['model', 'n', 'correct', 'accuracy', 'strict_accuracy', 'cost_usd', 'cost_per_correct']]
    st.dataframe(view, hide_index=True)
    st.bar_chart(view.set_index('model')['accuracy'])
    source(d['tasks'])
    st.subheader('05 policy candidates (validation, replayed)')
    if not missing(d['selection']):
        sel = d['selection']['value']
        cand = pd.DataFrame([{'name': c['name'], 'family': c['family'], 'accuracy': c['accuracy'],
                              'cost_per_correct': float(c['cost_per_correct']) if c['cost_per_correct'] else None,
                              'escalation_rate': c['escalation_rate']} for c in sel['candidates']])
        st.scatter_chart(cand, x='cost_per_correct', y='accuracy', color='family')
        st.write(f"Chosen before held-out: **{sel['chosen']['name']}** (rule: {sel['rule']}).")
        source(d['selection'])


def calibration(d):
    st.header('Calibration of the 04 success predictors')
    if missing(d['calibration']):
        return
    for model, info in d['calibration']['value'].items():
        st.subheader(f"{short(model)} ({info['learner']}; base rate {info['base_rate']:.3f})")
        rel = pd.DataFrame([b for b in info['reliability'] if b['n']])
        st.line_chart(rel.set_index('mean_p')[['observed']])
        st.caption(f"learner {info['learner_metrics']} · baseline {info['baseline']}")
    source(d['calibration'])


def latency(d):
    st.header('Latency')
    if missing(d['tasks']) or missing(d['live']):
        return
    df = pd.DataFrame(dd.model_summary(d['tasks']['value']))
    df['model'] = df['model'].map(short)
    st.subheader('Single calls in the matrix (measured wall time)')
    st.dataframe(df[['split', 'model', 'latency_p50_ms', 'latency_p95_ms']], hide_index=True)
    source(d['tasks'])
    live = d['live']['value']
    st.subheader('Live frozen policy on held-out (measured end to end)')
    st.write(f"p50 {live['latency_p50_ms']} ms, p95 {live['latency_p95_ms']} ms. {dd.headline(d).get('latency', '')}")
    lat = pd.DataFrame({'latency_ms': [r['latency_ms_measured'] for r in live['rows'] if r['latency_ms_measured']]})
    lat['bucket_ms'] = (lat['latency_ms'] // 250 * 250).astype(int)
    st.bar_chart(lat.groupby('bucket_ms').size())
    source(d['live'])
    st.caption('Replayed latencies (05, 06 replay) are kept on their own pages and never mixed with measured ones.')


def slices_page(d):
    st.header('Coverage and failure slices (descriptive only)')
    if missing(d['tasks']):
        return
    split = st.selectbox('Split', ['heldout', 'validation', 'train'], key='slice_split')
    s = dd.slices(d['tasks']['value'], split, records=raw_records())
    st.info('Descriptive only: no slice was used to choose or tune a policy. Slices with n < 20 are flagged small.')
    st.subheader('How many of the 3 models answered each task correctly')
    st.bar_chart(pd.DataFrame(s['coverage']).set_index('key')['n'])
    st.subheader('Outcomes by model')
    out = pd.DataFrame(s['outcome'])
    out['model'] = out['model'].map(short)
    st.dataframe(out.pivot(index='model', columns='outcome', values='n').fillna(0).astype(int))
    st.subheader('Accuracy by declared unit')
    du = pd.DataFrame(s['declared_unit'])
    du['key'] = du['key'].map(lambda k: f'{short(k[0])} / {k[1]}')
    st.dataframe(du, hide_index=True)
    st.subheader('Accuracy by company-year (largest groups)')
    st.dataframe(pd.DataFrame(s['company_year']).head(25), hide_index=True)
    st.subheader('Evidence type, answer type and question length (raw FinQA)')
    if 'evidence' in s:
        for name in ('evidence', 'answer_type', 'question_length'):
            t = pd.DataFrame(s[name])
            t['key'] = t['key'].map(lambda k: f'{short(k[0])} / {k[1]}')
            st.markdown(f'**{name.replace("_", " ")}**')
            st.dataframe(t, hide_index=True)
    else:
        st.info(f"Not shown: {s['raw_slices']}.")
    if split == 'heldout' and not missing(d['live']):
        st.subheader('Live frozen policy: status by validator flag')
        st.dataframe(pd.DataFrame(dd.live_slices(d['live']['value']['rows'])['status_confidence']), hide_index=True)
        source(d['live'])
    source(d['tasks'])


def operations(d):
    st.header('Operations (07 staging on AWS)')
    if missing(d['ops']):
        return
    ops = d['ops']['value']
    rows = [{'check': name, 'pass': str(doc.get('pass', '-'))} for name, doc in ops.items()]
    st.table(pd.DataFrame(rows))
    smoke = ops.get('smoke', {})
    if smoke:
        st.write(f"Smoke: {smoke['terminal']}/{smoke['n']} terminal, {smoke['correct']} correct, est. ${smoke['est_cost_usd']}, "
                 f"deployed-vs-local predictor max |Δp| {smoke['parity_max_abs_delta']}.")
    st.write('Promotion beyond staging is blocked because the 06 verdict failed. The stack was torn down the same day.')
    source(d['ops'])
    st.subheader('Billing')
    st.write(d['billing']['value'])
    source(d['billing'])


def main():
    st.set_page_config(page_title='AgentRoute', layout='wide')
    st.title('AgentRoute: cost-aware routing for financial QA')
    page = st.sidebar.radio('Page', PAGES)
    d = data()
    {'Overview': overview, 'Cost and quality': cost_quality, 'Calibration': calibration, 'Latency': latency,
     'Coverage and failure slices': slices_page, 'Operations': operations}[page](d)


main()
