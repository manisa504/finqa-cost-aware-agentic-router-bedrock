"""Build the GitHub Pages site (docs/index.html) from committed results. Stdlib only.

    python docs/site/build_site.py

Pages serves the docs/ folder of main. Every number on the page is computed through dashboard_data.
"""
import html
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.agentroute import dashboard_data as dd  # noqa: E402

REPO = 'https://github.com/manisa504/finqa-cost-aware-agentic-router-bedrock'
PRO, LITE, MICRO = 'us.amazon.nova-pro-v1:0', 'us.amazon.nova-lite-v1:0', 'us.amazon.nova-micro-v1:0'

DIAGRAMS = [
    ('01-system-overview', 'End-to-end system',
     'The local ML pipeline collects labels from Amazon Bedrock, trains and freezes the router, and deploys it as a '
     'serverless stack.'),
    ('02-serverless-request-path', 'Serverless request path',
     'An IAM-authenticated async API: submit returns 202, a Step Functions Standard workflow routes the task, and the '
     'client polls for status.'),
    ('03-routing-decision', 'One routing decision',
     'Pre-call features, calibrated success predictors, a budget- and deadline-aware policy, the model call and a '
     'label-free validator.'),
    ('04-budget-ledger-idempotency', 'Budget ledger and idempotency',
     'DynamoDB conditional writes handle duplicate submissions, duplicate events and concurrent budget races.'),
    ('05-security-observability', 'Security and observability',
     'Least-privilege roles, a private TLS-only bucket, redacted logs and three CloudWatch alarms.'),
    ('06-deploy-verify-teardown', 'Deploy, verify and tear down',
     'An AWS SAM deployment, five live checks, and a teardown that scans for leftover resources.'),
    ('07-data-collection-billing', 'Data collection and billing reconciliation',
     'Every Bedrock call is reserved, journaled and costed; billed usage is reconciled separately from the estimates.'),
]


def facts():
    d = dd.load_all(ROOT)
    tasks, g, live = d['tasks']['value'], d['gates']['value'], d['live']['value']
    held = {r['model']: r for r in dd.model_summary(tasks) if r['split'] == 'heldout'}
    c = dd.savings_ceiling(tasks)
    return {
        'n': len({r['task_id'] for r in tasks if r['split'] == 'heldout'}),
        'ratio': float(held[PRO]['cost_per_correct']) / float(held[LITE]['cost_per_correct']),
        'cheaper': c['cheaper_model_correct'], 'solvable': c['solvable'], 'ceiling': c['reduction'],
        'captured': g['G1']['reduction'], 'ci': g['G1']['reduction_ci'],
        'diff_pp': g['G2']['difference'] * 100, 'diff_ci': [v * 100 for v in g['G2']['ci']],
        'p95': g['G3']['policy_p95_ms'], 'pro_p95': g['G3']['premium_p95_ms'],
        'to_pro': live['final_models'].get(PRO, 0), 'live_n': live['n'],
        'acc': {k: held[m]['accuracy'] for k, m in (('Micro', MICRO), ('Lite', LITE), ('Pro', PRO))},
        'spend': float(d['spend']['value']['total_usd']),
    }


CSS = """
:root{--ink:#232F3E;--ink2:#545B64;--muted:#879196;--bg:#F7F8FA;--card:#fff;--pink:#E7157B;--amber:#F2A600;
--line:#E3E6EA;color-scheme:light}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 system-ui,-apple-system,'Segoe UI',Roboto,
Helvetica,Arial,sans-serif}
a{color:#0972D3}a:hover{text-decoration:none}
.wrap{max-width:1120px;margin:0 auto;padding:0 24px}
nav{position:sticky;top:0;z-index:5;background:rgba(247,248,250,.92);backdrop-filter:blur(8px);
border-bottom:1px solid var(--line)}
nav .wrap{display:flex;gap:22px;align-items:center;height:56px;overflow-x:auto;white-space:nowrap}
nav b{margin-right:auto;color:var(--ink)}nav a{color:var(--ink2);text-decoration:none;font-size:15px}
nav a:hover{color:var(--pink)}
header{padding:72px 0 40px}
.kicker{color:var(--pink);font-weight:600;letter-spacing:.12em;text-transform:uppercase;font-size:14px}
h1{font-size:clamp(40px,7vw,76px);line-height:1.02;margin:10px 0 16px;letter-spacing:-.02em}
.lede{font-size:clamp(18px,2.2vw,22px);color:var(--ink2);max-width:820px;margin:0}
.btns{display:flex;gap:12px;flex-wrap:wrap;margin-top:28px}
.btn{display:inline-block;padding:11px 18px;border-radius:10px;font-weight:600;text-decoration:none;font-size:15px}
.btn.primary{background:var(--ink);color:#fff}.btn.ghost{border:1.5px solid var(--ink);color:var(--ink)}
section{padding:56px 0;border-top:1px solid var(--line)}
h2{font-size:clamp(28px,4vw,40px);margin:0 0 10px;letter-spacing:-.01em}
h3{font-size:20px;margin:0 0 6px}
.sub{color:var(--ink2);max-width:820px;margin:0 0 28px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:16px;margin:8px 0 8px}
.tile{background:var(--card);border-radius:14px;padding:20px 22px;box-shadow:0 1px 3px rgba(35,47,62,.08)}
.tile .v{font-size:38px;font-weight:700;line-height:1.1;font-variant-numeric:tabular-nums}
.tile .l{color:var(--ink2);font-size:15px;margin-top:6px}
.card{background:var(--card);border-radius:16px;padding:18px;box-shadow:0 1px 3px rgba(35,47,62,.08);margin:0 0 20px}
.card img{width:100%;height:auto;display:block}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:20px}
@media (max-width:520px){.grid2{grid-template-columns:1fr}}
figure{margin:0}figcaption{color:var(--ink2);font-size:15px;padding:10px 4px 2px}
video{width:100%;border-radius:16px;box-shadow:0 2px 14px rgba(35,47,62,.12);background:#000;display:block}
ol.steps{counter-reset:s;list-style:none;padding:0;margin:0;display:grid;
grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}
ol.steps li{background:var(--card);border-radius:14px;padding:16px 18px 16px 56px;position:relative;
box-shadow:0 1px 3px rgba(35,47,62,.08);font-size:15px;color:var(--ink2)}
ol.steps li b{color:var(--ink);display:block;font-size:16px}
ol.steps li:before{counter-increment:s;content:counter(s);position:absolute;left:16px;top:16px;width:28px;height:28px;
border-radius:50%;background:var(--ink);color:#fff;font-weight:700;font-size:14px;display:flex;align-items:center;
justify-content:center}
table{border-collapse:collapse;width:100%;background:var(--card);border-radius:12px;overflow:hidden;font-size:15px}
td,th{padding:12px 14px;border-bottom:1px solid var(--line);text-align:left}th{background:#EEF0F3}
ul.clean{padding-left:20px}ul.clean li{margin:6px 0}
.note{color:var(--muted);font-size:14px}
footer{padding:40px 0 60px;color:var(--ink2);font-size:15px;border-top:1px solid var(--line)}
"""


def page(f):
    e = html.escape
    diag = ''.join(
        f'<figure class="card"><a href="architecture/{n}.png"><img loading="lazy" src="architecture/{n}.png" '
        f'alt="{e(t)} architecture diagram"></a><figcaption><b>{i}. {e(t)}.</b> {e(c)}</figcaption></figure>'
        for i, (n, t, c) in enumerate(DIAGRAMS, 1))
    chart = lambda n, alt: (f'<figure class="card"><a href="charts/{n}.svg"><img loading="lazy" src="charts/{n}.svg" '  # noqa: E731
                            f'alt="{e(alt)}"></a></figure>')
    a = f['acc']
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentRoute: a cost-aware agentic router for financial QA on Amazon Bedrock</title>
<meta name="description" content="A cost-aware agentic router for financial question answering on Amazon Bedrock, built end to end by Manisha Shah.">
<meta property="og:title" content="AgentRoute: cost-aware agentic routing on Amazon Bedrock">
<meta property="og:description" content="Learned routing across Nova Micro, Lite and Pro, a sealed held-out study, and a serverless AWS deployment.">
<meta property="og:image" content="media/explainer-poster.png">
<style>{CSS}</style></head><body>
<nav><div class="wrap"><b>AgentRoute</b><a href="#video">Video</a><a href="#why">Why</a><a href="#how">How it works</a>
<a href="#results">Results</a><a href="#architecture">Architecture</a><a href="#rigor">Rigor</a>
<a href="{REPO}">GitHub</a></div></nav>

<header><div class="wrap">
<div class="kicker">Portfolio project · Manisha Shah · Senior Data Scientist / ML Engineer</div>
<h1>AgentRoute</h1>
<p class="lede">A cost-aware agentic router for financial question answering on Amazon Bedrock. Before each call it
predicts which model will answer correctly, picks the cheapest one likely to be right within budget and deadline, and
checks the answer, from raw data to a tested serverless deployment on AWS.</p>
<div class="btns"><a class="btn primary" href="#video">Watch the 1-minute explainer</a>
<a class="btn ghost" href="{REPO}">Code on GitHub</a><a class="btn ghost" href="{REPO}/blob/main/docs/MODEL_CARD.md">Model card</a></div>
</div></header>

<section id="video"><div class="wrap">
<h2>One-minute explainer</h2>
<p class="sub">Narrated walkthrough of the problem, the routing decision, the AWS deployment and the results.</p>
<video controls preload="metadata" playsinline poster="media/explainer-poster.png">
<source src="media/agentroute-explainer.mp4" type="video/mp4"></video>
</div></section>

<section id="why"><div class="wrap">
<h2>Why route at all</h2>
<p class="sub">On {f['n']} held-out questions, Nova Pro costs about {f['ratio']:.0f} times as much per correct answer
as Nova Lite. Most questions do not need it: a cheaper Nova model answered {f['cheaper']} of the {f['solvable']}
questions that any model solved.</p>
<div class="tiles">
<div class="tile"><div class="v">{f['ratio']:.0f}×</div><div class="l">Pro vs Lite cost per correct answer</div></div>
<div class="tile"><div class="v">{f['cheaper']} / {f['solvable']}</div><div class="l">solvable questions a cheaper model got right</div></div>
<div class="tile"><div class="v">{f['ceiling']:.0%}</div><div class="l">savings ceiling with perfect routing (hindsight)</div></div>
</div>
<div class="grid2" style="margin-top:20px">{chart('01-cheapest-correct-model', 'Cheapest Nova model that answered each held-out question')}
{chart('02-cost-per-correct', 'Cost per correct answer by model')}</div>
</div></section>

<section id="how"><div class="wrap">
<h2>How one request is routed</h2>
<p class="sub">Only what is known before the call is used. Labels, reasoning programs, retrieval ranks and post-call
telemetry never enter the router.</p>
<ol class="steps">
<li><b>Load</b>Exact keys and size limits; financial text is data, never executed.</li>
<li><b>Claim</b>A conditional DynamoDB write, so a duplicate event exits without a model call.</li>
<li><b>Features</b>Statistics of the question, table and text.</li>
<li><b>Predict</b>Each model's calibrated probability of answering correctly.</li>
<li><b>Decide</b>Cheapest model with an estimate of at least 0.75, else Pro; skip models that miss deadline or budget.</li>
<li><b>Reserve</b>Worst-case cost reserved in the ledger before the call.</li>
<li><b>Call and validate</b>Bedrock Converse at temperature 0; label-free checks of schema, unit and arithmetic.</li>
<li><b>Settle</b>Refund the unused reservation and write the result once.</li>
</ol>
<div class="card" style="margin-top:24px"><img loading="lazy" src="architecture/03-routing-decision.png" alt="Routing decision diagram"></div>
</div></section>

<section id="results"><div class="wrap">
<h2>Results on a sealed test set</h2>
<p class="sub">The router was frozen before the {f['n']}-question held-out set was unsealed, and nothing was tuned on
it.</p>
<div class="tiles">
<div class="tile"><div class="v">{abs(f['diff_pp']):.2f} pp</div><div class="l">accuracy gap to Nova Pro (replayed)</div></div>
<div class="tile"><div class="v">{f['captured']:.1%}</div><div class="l">lower cost per correct answer than always-Pro</div></div>
<div class="tile"><div class="v">{f['to_pro']} / {f['live_n']}</div><div class="l">live requests the router kept on Pro</div></div>
<div class="tile"><div class="v">${f['spend']:.2f}</div><div class="l">estimated Bedrock spend for every experiment</div></div>
</div>
<p style="margin-top:22px"><b>Key finding: difficulty prediction is the lever.</b> Routing from the question alone
captured {f['captured']:.1%} lower cost per correct answer (95% CI {f['ci'][0]:.1%} to {f['ci'][1]:.1%}) while
holding quality. Pre-call difficulty signals are weak, so the router protected quality by keeping almost every request
on Pro. Stronger pre-call features and wider price tiers, such as Nova vs Claude vs Fable, are what turn the
{f['ceiling']:.0%} ceiling into realised savings.</p>
<div class="grid2">{chart('03-accuracy', 'Accuracy by model and router')}{chart('04-savings-ceiling', 'Savings ceiling versus captured')}
{chart('05-live-routing', 'Where the live router sent requests')}{chart('06-live-latency', 'Live latency distribution')}</div>
<table><tr><th>Measure</th><th>Router vs always-Pro</th></tr>
<tr><td>Cost per correct answer (replayed)</td><td><b>{f['captured']:.1%} lower</b> (95% CI {f['ci'][0]:.1%} to {f['ci'][1]:.1%})</td></tr>
<tr><td>Accuracy difference (replayed)</td><td><b>{f['diff_pp']:+.2f} pp</b> (95% CI {f['diff_ci'][0]:.2f} to {f['diff_ci'][1]:.2f})</td></tr>
<tr><td>p95 latency (measured live, end to end)</td><td><b>{f['p95']:,.0f} ms</b> vs {f['pro_p95']:,} ms for a single Pro call</td></tr>
<tr><td>Held-out accuracy by model</td><td>Micro {a['Micro']:.3f} · Lite {a['Lite']:.3f} · Pro {a['Pro']:.3f}</td></tr>
</table>
<p class="note">Costs are list-price estimates from logged tokens; billing reconciliation is pending. The live p95
includes a slow group of requests consistent with one retry backoff (unconfirmed; attempt logging was added
afterwards).</p>
</div></section>

<section id="architecture"><div class="wrap">
<h2>Architecture</h2>
<p class="sub">Seven diagrams drawn in draw.io with the official AWS Architecture Icons. Every resource matches the
deployed SAM template. Tap a diagram to open it full size.</p>
{diag}
</div></section>

<section id="rigor"><div class="wrap">
<h2>Engineering practices</h2>
<div class="grid2">
<div class="card"><h3>No leakage by construction</h3><p>Prompts and router features are built from an allowlist of
fields; a sentinel test proves answer fields cannot reach them. All model outcomes for a question stay in one split.</p></div>
<div class="card"><h3>One look at the test set</h3><p>The held-out split stayed sealed until the frozen policy unsealed
it once. The policy file is hash-pinned to the seal.</p></div>
<div class="card"><h3>Money is reserved before it is spent</h3><p>Every paid call reserves its worst case first, stops
on an unknown price, and resumes from a journal without paying twice. Estimated and billed cost are kept apart.</p></div>
<div class="card"><h3>Production habits in staging</h3><p>IAM-only API access, least-privilege roles, a private bucket,
redacted logs, alarms, a tested rollback, and a teardown that measures leftovers.</p></div>
</div>
<h3 style="margin-top:12px">What comes next</h3>
<ul class="clean"><li>Wider price tiers: Claude and Fable next to Nova (Claude access on Bedrock is pending for this
account).</li><li>Stronger pre-call difficulty features from the question, table and document.</li>
<li>Validator-driven escalation: cheap model first, escalate when the validator flags the answer.</li></ul>
</div></section>

<footer><div class="wrap">Built by Manisha Shah. Data: FinQA (Chen et al., EMNLP 2021). Every number on this page is
generated from committed run files by <a href="{REPO}/blob/main/docs/site/build_site.py">docs/site/build_site.py</a>.
· <a href="{REPO}">Source on GitHub</a></div></footer>
</body></html>
"""


def main():
    out = ROOT / 'docs' / 'index.html'
    out.write_text(page(facts()), encoding='utf-8')
    (ROOT / 'docs' / '.nojekyll').write_text('', encoding='utf-8')
    print('wrote', out.relative_to(ROOT))


if __name__ == '__main__':
    main()
