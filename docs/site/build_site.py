"""Build the GitHub Pages site (docs/index.html) from committed results. Stdlib only.

    python docs/site/build_site.py

Pages serves the docs/ folder of main. Every number on the page is computed through dashboard_data.
Fonts: Geist and Geist Mono (SIL Open Font License 1.1), self-hosted in docs/assets.
The hero animation is decorative; its lane weights are the measured cheapest-correct-model counts.
"""
import html
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.agentroute import dashboard_data as dd  # noqa: E402

REPO = 'https://github.com/manisa504/finqa-cost-aware-agentic-router-bedrock'
PRO, LITE, MICRO = 'us.amazon.nova-pro-v1:0', 'us.amazon.nova-lite-v1:0', 'us.amazon.nova-micro-v1:0'

DIAGRAMS = [
    ('01-system-overview', 'System',
     'The local ML pipeline collects labels from Amazon Bedrock, trains and freezes the router, and deploys it as a '
     'serverless stack.'),
    ('02-serverless-request-path', 'Request path',
     'An IAM-authenticated async API: submit returns 202, a Step Functions Standard workflow routes the task, and the '
     'client polls for status.'),
    ('03-routing-decision', 'Routing decision',
     'Pre-call features, calibrated success predictors, a budget- and deadline-aware policy, the model call and a '
     'label-free validator.'),
    ('04-budget-ledger-idempotency', 'Budget ledger',
     'DynamoDB conditional writes handle duplicate submissions, duplicate events and concurrent budget races.'),
    ('05-security-observability', 'Security',
     'Least-privilege roles, a private TLS-only bucket, redacted logs and three CloudWatch alarms.'),
    ('06-deploy-verify-teardown', 'Deploy & teardown',
     'An AWS SAM deployment, five live checks, and a teardown that scans for leftover resources.'),
    ('07-data-collection-billing', 'Data & billing',
     'Every Bedrock call is reserved, journaled and costed; billed usage is reconciled separately from the estimates.'),
]

CHARTS = [
    ('01-cheapest-correct-model', 'Cheapest correct', 'The cheapest Nova model that answered each held-out question.'),
    ('02-cost-per-correct', 'Cost per correct', 'Estimated USD per 1,000 correct answers on the held-out set.'),
    ('03-accuracy', 'Accuracy', 'Share of held-out questions answered correctly; router replayed on identical responses.'),
    ('04-savings-ceiling', 'Ceiling', 'Hindsight savings ceiling (descriptive only) next to what the router captured.'),
    ('05-live-routing', 'Live routing', 'Final model chosen for each live held-out request.'),
    ('06-live-latency', 'Live latency', 'End-to-end latency of the live run through the deployed stack.'),
]

STEPS = [
    ('Load', 'Strict input contract',
     'The request is parsed against exact keys and size limits. Financial text is treated as data and never executed.',
     ['allowlisted fields', 'size limits', 'untrusted input'],
     ['Unknown keys are rejected, not ignored.', 'Answer, program and retrieval fields cannot reach the prompt.']),
    ('Claim', 'Idempotent start',
     'A conditional DynamoDB write claims the task, so a duplicate event exits before any model call.',
     ['DynamoDB', 'conditional write', 'exactly once'],
     ['Duplicate submissions return the original task.', 'Duplicate Step Functions events stop at the claim.']),
    ('Features', 'Pre-call features only',
     'Statistics of the question, table and surrounding text: what is known before any model is called.',
     ['question', 'table shape', 'text length'],
     ['No labels, reasoning programs, retrieval ranks or post-call telemetry.',
      'A sentinel test proves gold fields cannot leak in.']),
    ('Predict', 'Calibrated success estimates',
     'One predictor per model estimates the probability that the model answers this question correctly.',
     ['Nova Micro', 'Nova Lite', 'Nova Pro'],
     ['Trained and calibrated on the development split only.', 'Frozen and hash-pinned before the test set opened.']),
    ('Decide', 'Cheapest model likely to be right',
     'Pick the cheapest model whose estimate is at least 0.75; otherwise use Nova Pro. Models that would miss the '
     'deadline or budget are skipped.',
     ['threshold 0.75', 'deadline-aware', 'budget-aware'],
     ['The threshold was chosen on development data.', 'Falls back to the premium model when unsure.']),
    ('Reserve', 'Money before the call',
     'The worst-case cost of the call is reserved in the ledger first, and the call stops on an unknown price.',
     ['worst-case reservation', 'ledger', 'fail closed'],
     ['Concurrent budget races are settled by conditional writes.', 'Unknown model price means no call.']),
    ('Call & validate', 'Converse, then check',
     'Amazon Bedrock Converse at temperature 0, followed by label-free checks of schema, unit and arithmetic.',
     ['Bedrock Converse', 'temperature 0', 'label-free validator'],
     ['maxTokens is always set explicitly.', 'The validator never sees the gold answer.']),
    ('Settle', 'Refund and record once',
     'The unused part of the reservation is refunded and the result is written exactly once.',
     ['refund', 'single write', 'auditable'],
     ['Every call is journaled with tokens and estimated cost.',
      'Billed cost is reconciled separately from estimates.']),
]

RIGOR = [
    ('No leakage by construction', 'Prompts and router features come from an allowlist of fields; a sentinel test '
     'proves answer fields cannot reach them. All model outcomes for a question stay in one split.'),
    ('One look at the test set', 'The held-out split stayed sealed until the frozen policy unsealed it once. The '
     'policy file is hash-pinned to the seal.'),
    ('Money is reserved before it is spent', 'Every paid call reserves its worst case first, stops on an unknown '
     'price, and resumes from a journal without paying twice. Estimated and billed cost are kept apart.'),
    ('Production habits in staging', 'IAM-only API access, least-privilege roles, a private bucket, redacted logs, '
     'alarms, a tested rollback, and a teardown that measures leftovers.'),
]


def facts():
    d = dd.load_all(ROOT)
    tasks, g, live = d['tasks']['value'], d['gates']['value'], d['live']['value']
    held = {r['model']: r for r in dd.model_summary(tasks) if r['split'] == 'heldout'}
    c = dd.savings_ceiling(tasks)
    replay = g['secondary']['replay_policy']
    by = defaultdict(dict)
    for r in tasks:
        if r['split'] == 'heldout':
            by[r['task_id']][r['model']] = r
    who = Counter('micro' if v[MICRO]['correct'] else 'lite' if v[LITE]['correct'] else 'pro' if v[PRO]['correct']
                  else 'none' for v in by.values())
    cpc = {k: float(held[m]['cost_per_correct']) * 1000 for k, m in (('Micro', MICRO), ('Lite', LITE), ('Pro', PRO))}
    cpc['Router'] = float(replay['cost_per_correct']) * 1000
    cpc['Best'] = cpc['Pro'] * (1 - c['reduction'])
    return {
        'n': len(by),
        'ratio': float(held[PRO]['cost_per_correct']) / float(held[LITE]['cost_per_correct']),
        'cheaper': c['cheaper_model_correct'], 'solvable': c['solvable'], 'ceiling': c['reduction'],
        'captured': g['G1']['reduction'], 'ci': g['G1']['reduction_ci'],
        'diff_pp': g['G2']['difference'] * 100, 'diff_ci': [v * 100 for v in g['G2']['ci']],
        'p95': g['G3']['policy_p95_ms'], 'pro_p95': g['G3']['premium_p95_ms'],
        'to_pro': live['final_models'].get(PRO, 0), 'to_lite': live['final_models'].get(LITE, 0),
        'live_n': live['n'], 'p50': live['latency_p50_ms'], 'slow': live['latency_over_2s'],
        'slow_gap': live['slow_gap_ms'],
        'acc': {k: held[m]['accuracy'] for k, m in (('Micro', MICRO), ('Lite', LITE), ('Pro', PRO))},
        'router_acc': replay['accuracy'], 'cpc': cpc,
        'who': {k: who[k] for k in ('micro', 'lite', 'pro', 'none')},
        'spend': float(d['spend']['value']['total_usd']),
    }


CSS = """
@font-face{font-family:Geist;src:url(assets/geist-latin.woff2) format("woff2");font-weight:100 900;font-display:swap}
@font-face{font-family:GeistMono;src:url(assets/geist-mono-latin.woff2) format("woff2");font-weight:100 900;
font-display:swap}
:root{--bg:#060914;--bg2:#0a0f1f;--panel:#0d1428;--line:rgba(148,163,184,.14);--line2:rgba(148,163,184,.24);
--ink:#eef2ff;--muted:#94a3b8;--dim:#64748b;--blue:#3b82f6;--blue2:#60a5fa;--pink:#f43f5e;--green:#22c55e;
--micro:#257de0;--lite:#f47230;--pro:#00b894;--router:#f2a600;color-scheme:dark}
*{box-sizing:border-box}html{scroll-behavior:smooth}
body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 Geist,system-ui,sans-serif;
-webkit-font-smoothing:antialiased;overflow-x:hidden}
a{color:var(--blue2);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1180px;margin:0 auto;padding:0 24px}
.mono{font-family:GeistMono,ui-monospace,monospace}
.eyebrow{font-family:GeistMono,monospace;font-size:13px;letter-spacing:.14em;text-transform:uppercase;
color:var(--blue2);margin-bottom:14px}
h2{font-size:clamp(32px,4.6vw,56px);line-height:1.04;letter-spacing:-.04em;margin:0 0 18px;font-weight:640}
h3{margin:0 0 6px;font-size:20px;letter-spacing:-.015em}
p.lead{color:var(--muted);font-size:clamp(17px,1.8vw,20px);max-width:740px;margin:0 0 34px}
p.lead b{color:var(--ink);font-weight:600}
section{padding:120px 0 0;position:relative}
.grad{background:linear-gradient(92deg,#93c5fd 0%,#3b82f6 45%,#f43f5e 100%);-webkit-background-clip:text;
background-clip:text;color:transparent}
.reveal{opacity:0;transform:translateY(18px);transition:opacity .8s ease,transform .8s ease}
.reveal.inview{opacity:1;transform:none}
nav.top{position:fixed;inset:0 0 auto 0;z-index:50;transition:background .3s,border-color .3s;
border-bottom:1px solid transparent}
nav.top.scrolled{background:rgba(6,9,20,.72);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
border-color:var(--line)}
nav.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.brand{display:flex;align-items:center;gap:10px;font-weight:650;letter-spacing:-.02em;color:var(--ink);font-size:18px}
.brand:hover{text-decoration:none}.brand svg{width:26px;height:26px}
nav.top .links a{color:var(--muted);margin-left:26px;font-size:14px}
nav.top .links a:hover{color:var(--ink);text-decoration:none}
nav.top .links a.gh{color:var(--ink);border:1px solid var(--line2);padding:7px 14px;border-radius:999px}
.hero{position:relative;min-height:100vh;min-height:100svh;display:flex;align-items:center;overflow:hidden}
.hero canvas{position:absolute;inset:0;width:100%;height:100%}
.hero::after{content:"";position:absolute;inset:0;pointer-events:none;background:
linear-gradient(90deg,rgba(6,9,20,.94) 0%,rgba(6,9,20,.7) 36%,rgba(6,9,20,.05) 70%,rgba(6,9,20,.2) 100%),
linear-gradient(0deg,var(--bg) 0%,rgba(6,9,20,0) 26%)}
.hero .wrap{position:relative;z-index:2;width:100%;padding-top:70px}
.hero h1{font-size:clamp(46px,7.6vw,104px);line-height:.96;letter-spacing:-.055em;margin:0 0 26px;font-weight:700;
max-width:860px}
.hero .lede{font-size:clamp(18px,2vw,22px);color:#cbd5e1;max-width:620px;margin:0 0 36px}
.hero .lede b{color:var(--ink);font-weight:600}
.btns a{display:inline-flex;align-items:center;gap:8px;padding:14px 22px;border-radius:12px;font-weight:600;
margin:0 12px 12px 0;font-size:16px;transition:transform .2s,box-shadow .2s}
.btns a:hover{text-decoration:none;transform:translateY(-1px)}
.btns .primary{background:var(--blue);color:#fff;box-shadow:0 10px 30px rgba(59,130,246,.35)}
.btns .primary:hover{box-shadow:0 14px 40px rgba(59,130,246,.5)}
.btns .ghost{border:1px solid var(--line2);color:var(--ink);background:rgba(255,255,255,.03)}
.ticker{display:inline-flex;align-items:center;gap:12px;font-family:GeistMono,monospace;font-size:13px;
color:var(--muted);border:1px solid var(--line2);background:rgba(13,20,40,.6);backdrop-filter:blur(6px);
padding:8px 14px;border-radius:999px;margin-bottom:30px;flex-wrap:wrap}
.ticker .live{color:var(--green);display:inline-flex;align-items:center;gap:7px}
.ticker .live::before{content:"";width:8px;height:8px;border-radius:50%;background:var(--green);animation:pulse 2s infinite}
.ticker .hi{color:#fcd34d}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(34,197,94,.55)}70%{box-shadow:0 0 0 9px rgba(34,197,94,0)}
100%{box-shadow:0 0 0 0 rgba(34,197,94,0)}}
.lanes{position:absolute;right:calc(10% + 16px);top:0;bottom:0;z-index:2;font-family:GeistMono,monospace;
font-size:12px;color:var(--muted);pointer-events:none}
.lanes span{position:absolute;right:0;transform:translateY(-50%);white-space:nowrap}
.scrollhint{position:absolute;bottom:28px;left:50%;transform:translateX(-50%);z-index:2;color:var(--dim);
font-size:12px;font-family:GeistMono,monospace;letter-spacing:.2em}
.split{display:grid;grid-template-columns:1fr 1.15fr;gap:56px;align-items:center}
.card{background:linear-gradient(180deg,var(--panel),var(--bg2));border:1px solid var(--line);border-radius:22px;
padding:26px}
.card .meta{display:flex;justify-content:space-between;font-family:GeistMono,monospace;font-size:13px;
color:var(--muted);margin-bottom:16px;gap:12px;flex-wrap:wrap}
.stack{display:flex;height:46px;border-radius:10px;overflow:hidden;gap:2px;background:var(--bg)}
.stack span{display:block;width:0;transition:width 1.2s cubic-bezier(.2,.8,.2,1)}
.legend{display:grid;grid-template-columns:repeat(2,1fr);gap:12px 20px;margin-top:22px}
.legend div{display:flex;gap:10px;align-items:baseline}
.legend i{width:10px;height:10px;border-radius:3px;flex:none;transform:translateY(1px)}
.legend b{font-family:GeistMono,monospace;font-weight:500;font-size:20px}
.legend small{color:var(--muted);font-size:14px}
.card .cap{font-family:GeistMono,monospace;font-size:13px;color:var(--muted);margin-top:18px}
.card .cap b{color:#fcd34d;font-weight:500}
.stats{display:grid;grid-template-columns:repeat(6,1fr);gap:1px;background:var(--line);border:1px solid var(--line);
border-radius:20px;overflow:hidden;margin-top:72px}
.stat{background:var(--bg2);padding:28px 22px}
.stat .v{font-size:clamp(30px,3.4vw,44px);font-weight:680;letter-spacing:-.04em;line-height:1;
font-variant-numeric:tabular-nums}
.stat .v.ok{color:#86efac}.stat .v.am{color:#fcd34d}
.stat .k{color:var(--muted);font-size:14px;margin-top:10px;line-height:1.4}
.footnote{color:var(--dim);font-size:14px;margin-top:16px;max-width:900px}
.player{border-radius:22px;overflow:hidden;border:1px solid var(--line2);
box-shadow:0 40px 120px rgba(59,130,246,.18),0 0 0 1px rgba(255,255,255,.03);background:#000}
.player video{width:100%;display:block}
.walk{display:grid;grid-template-columns:300px 1fr;gap:26px}
.steps{display:flex;flex-direction:column;gap:4px}
.steps button{all:unset;cursor:pointer;display:grid;grid-template-columns:32px 1fr;gap:10px;align-items:center;
padding:11px 14px;border-radius:14px;border:1px solid transparent;color:var(--muted);transition:background .2s}
.steps button .n{font-family:GeistMono,monospace;font-size:12px;width:26px;height:26px;border-radius:8px;
display:grid;place-items:center;border:1px solid var(--line2);color:var(--dim)}
.steps button b{color:var(--ink);font-weight:600;font-size:16px}
.steps button.on{background:var(--panel);border-color:var(--line2)}
.steps button.on .n{background:var(--blue);border-color:var(--blue);color:#fff}
.steps button:focus-visible,.tabs button:focus-visible{outline:2px solid var(--blue2)}
.stage{background:linear-gradient(180deg,var(--panel),var(--bg2));border:1px solid var(--line);border-radius:22px;
padding:34px;min-height:420px;position:relative;overflow:hidden}
.stage .pane{display:none;animation:fadein .45s ease}.stage .pane.on{display:block}
@keyframes fadein{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}
.stage .no{font-family:GeistMono,monospace;color:var(--dim);font-size:13px}
.stage h3{font-size:28px;margin-top:8px}
.stage .quote{font-size:clamp(19px,2vw,24px);line-height:1.4;letter-spacing:-.01em;margin:10px 0 20px}
.pill{display:inline-block;font-family:GeistMono,monospace;font-size:12px;padding:4px 10px;border-radius:999px;
border:1px solid rgba(59,130,246,.45);color:#bfdbfe;margin:0 8px 8px 0}
ul.ev{padding:0;margin:18px 0 0;list-style:none}
ul.ev li{padding:12px 0;border-top:1px solid var(--line);color:var(--muted);font-size:15px}
ul.ev li::before{content:"→";color:var(--blue2);margin-right:10px;font-family:GeistMono,monospace}
.stage .prog{position:absolute;left:0;bottom:0;height:3px;background:linear-gradient(90deg,#2563eb,#f43f5e);
transition:width .4s ease}
.tablewrap{overflow-x:auto;border:1px solid var(--line);border-radius:18px;background:var(--bg2)}
table.router{border-collapse:collapse;width:100%;min-width:640px;font-size:15px}
table.router th,table.router td{padding:16px 18px;border-bottom:1px solid var(--line);text-align:left;
white-space:nowrap}
table.router th{color:var(--dim);font-weight:500;font-size:12px;text-transform:uppercase;letter-spacing:.08em}
table.router tr:last-child td{border-bottom:0}
table.router tr.active td{background:rgba(242,166,0,.07)}
table.router .m{display:flex;align-items:center;gap:10px}
table.router .m i{width:10px;height:10px;border-radius:3px}
table.router .acc{display:grid;grid-template-columns:58px 140px;align-items:center;gap:10px;
font-family:GeistMono,monospace}
table.router .acc .t{display:block;height:6px;border-radius:3px;background:rgba(148,163,184,.14);overflow:hidden}
table.router .acc .f{display:block;height:100%;width:0;border-radius:3px;
transition:width 1.1s cubic-bezier(.2,.8,.2,1)}
table.router td.n{font-family:GeistMono,monospace}
.tag{font-family:GeistMono,monospace;font-size:11px;color:#fcd34d;border:1px solid rgba(242,166,0,.5);
border-radius:6px;padding:2px 7px;margin-left:8px}
.tag.dim{color:var(--muted);border-color:var(--line2)}
.callout{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:22px}
.callout .card h3{font-size:18px}.callout .card p{color:var(--muted);font-size:15px;margin:6px 0 0}
.tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}
.tabs button{all:unset;cursor:pointer;padding:9px 16px;border-radius:999px;border:1px solid var(--line2);
color:var(--muted);font-size:14px;transition:background .2s,color .2s}
.tabs button.on{background:var(--ink);color:var(--bg);border-color:var(--ink)}
.browser{border-radius:16px;overflow:hidden;border:1px solid var(--line2);background:#fff;
box-shadow:0 40px 100px rgba(0,0,0,.45)}
.browser .bar{display:flex;align-items:center;gap:7px;height:38px;padding:0 14px;background:#eef1f6}
.browser .bar i{width:11px;height:11px;border-radius:50%;background:#cbd5e1;display:inline-block;flex:none}
.browser .bar .url{margin-left:14px;font-family:GeistMono,monospace;font-size:12px;color:#64748b;background:#fff;
border-radius:7px;padding:3px 12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.browser a{display:block}.browser img{width:100%;display:block;transition:opacity .25s}
.shotcap{color:var(--muted);font-size:15px;margin-top:14px}
.rigor{border-radius:28px;border:1px solid var(--line);background:radial-gradient(ellipse 60% 80% at 85% 0%,
rgba(59,130,246,.16),transparent 70%),radial-gradient(ellipse 50% 60% at 0% 100%,rgba(244,63,94,.10),transparent 70%),
#070b18;padding:clamp(28px,5vw,64px)}
.rgrid{display:grid;grid-template-columns:repeat(2,1fr);gap:18px;margin-top:10px}
.rgrid .card p{color:var(--muted);margin:8px 0 0;font-size:15px}
.rgrid .card h3::before{content:"";display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--green);
margin-right:10px;transform:translateY(-2px);box-shadow:0 0 12px var(--green)}
.next{display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:40px}
.next div{border-top:1px solid var(--line2);padding-top:16px;color:var(--muted);font-size:15px}
.next b{display:block;color:var(--ink);font-size:16px;margin-bottom:4px}
footer{margin-top:120px;padding:40px 0 60px;border-top:1px solid var(--line);color:var(--dim);font-size:14px}
footer .wrap{display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap}
@media (max-width:980px){.stats{grid-template-columns:repeat(3,1fr)}.split{grid-template-columns:1fr;gap:36px}
.callout,.next{grid-template-columns:1fr}}
@media (max-width:760px){section{padding-top:88px}nav.top .links a:not(.gh){display:none}.lanes{display:none}
.walk{grid-template-columns:1fr}.steps{flex-direction:row;overflow-x:auto;gap:6px;padding-bottom:4px}
.steps button{grid-template-columns:26px auto;white-space:nowrap;padding:9px 12px}.stage{padding:24px;min-height:0}
.stage h3{font-size:22px}.stats{grid-template-columns:repeat(2,1fr)}.rgrid{grid-template-columns:1fr}
.legend b{font-size:18px}.hero{align-items:flex-end;padding-bottom:70px}.hero .wrap{padding-top:250px}
table.router{min-width:0;font-size:14px}table.router th,table.router td{padding:12px 10px;white-space:normal}
table.router .acc{grid-template-columns:auto}table.router .acc .t{display:none}.tag{display:none}.ticker .rule{display:none}
.hero::after{background:linear-gradient(0deg,var(--bg) 0%,rgba(6,9,20,.88) 55%,rgba(6,9,20,.2) 100%)}}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}
.reveal{opacity:1;transform:none}}
"""

JS = """
(function(){
var nav=document.querySelector('nav.top');
function onScroll(){nav.classList.toggle('scrolled',window.scrollY>30)}
window.addEventListener('scroll',onScroll,{passive:true});onScroll();
function fill(el){el.querySelectorAll('[data-w]').forEach(function(b){b.style.width=b.dataset.w})}
var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){
e.target.classList.add('inview');fill(e.target);io.unobserve(e.target)}})},{threshold:.12});
document.querySelectorAll('.reveal').forEach(function(el){io.observe(el)});
var btns=document.querySelectorAll('.steps button'),panes=document.querySelectorAll('.stage .pane'),
prog=document.querySelector('.stage .prog'),cur=0,timer=null,touched=false;
function show(i){cur=i;btns.forEach(function(b,j){b.classList.toggle('on',j===i);
b.setAttribute('aria-selected',j===i?'true':'false')});
panes.forEach(function(p,j){p.classList.toggle('on',j===i)});prog.style.width=((i+1)/panes.length*100)+'%'}
btns.forEach(function(b,i){b.addEventListener('click',function(){touched=true;clearInterval(timer);show(i)})});
new IntersectionObserver(function(es){es.forEach(function(e){clearInterval(timer);
if(e.isIntersecting&&!touched){timer=setInterval(function(){show((cur+1)%panes.length)},4200)}})},{threshold:.4})
.observe(document.querySelector('.walk'));show(0);
document.querySelectorAll('[data-gallery]').forEach(function(g){
var img=g.querySelector('img'),link=g.querySelector('.browser a'),url=g.querySelector('.url'),
cap=g.querySelector('.shotcap'),tabs=g.querySelectorAll('.tabs button');
tabs.forEach(function(b){b.addEventListener('click',function(){
tabs.forEach(function(x){x.classList.toggle('on',x===b)});img.style.opacity=0;
setTimeout(function(){img.src=b.dataset.src;img.alt=b.dataset.alt;img.style.opacity=1},150);
link.href=b.dataset.src;url.textContent=b.dataset.src;cap.textContent=b.dataset.cap})})});
var cv=document.getElementById('flow'),ctx=cv.getContext('2d'),W,H,parts=[];
var lanes=JSON.parse(cv.dataset.lanes),total=lanes.reduce(function(s,l){return s+l.w},0);
var labels=document.querySelectorAll('.lanes span');
var still=window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function geo(){var mob=W<760;return{nx:mob?W*.5:W*.7,ny:mob?H*.17:H*.5,ex:mob?W*.94:W*.9,
ys:lanes.map(function(l,i){return mob?H*(.07+i*.1):H*(.3+i*.2)})}}
function size(){var d=Math.min(window.devicePixelRatio||1,2);W=cv.clientWidth;H=cv.clientHeight;
cv.width=W*d;cv.height=H*d;ctx.setTransform(d,0,0,d,0,0);
var g=geo();labels.forEach(function(s,i){s.style.top=(g.ys[i]-24)+'px'})}
function pick(){var r=Math.random()*total;for(var i=0;i<lanes.length;i++){r-=lanes[i].w;if(r<=0)return i}return 0}
function spawn(){var g=geo();parts.push({x:-10,y:g.ny+(Math.random()-.5)*H*.5,lane:pick(),t:0,
s:.004+Math.random()*.004,r:1.2+Math.random()*1.6})}
function bez(a,b,c,t){var u=1-t;return u*u*a+2*u*t*b+t*t*c}
function frame(){var g=geo(),i;ctx.clearRect(0,0,W,H);ctx.strokeStyle='rgba(148,163,184,.05)';ctx.lineWidth=1;
for(i=0;i<W;i+=48){ctx.beginPath();ctx.moveTo(i,0);ctx.lineTo(i,H);ctx.stroke()}
for(i=0;i<H;i+=48){ctx.beginPath();ctx.moveTo(0,i);ctx.lineTo(W,i);ctx.stroke()}
lanes.forEach(function(l,k){ctx.strokeStyle=l.c+'40';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(g.nx,g.ny);
ctx.quadraticCurveTo((g.nx+g.ex)/2,g.ys[k],g.ex,g.ys[k]);ctx.stroke();ctx.fillStyle=l.c;ctx.shadowColor=l.c;
ctx.shadowBlur=18;ctx.beginPath();ctx.arc(g.ex,g.ys[k],5,0,7);ctx.fill();ctx.shadowBlur=0});
var pulse=.6+.4*Math.sin(Date.now()/500),rg=ctx.createRadialGradient(g.nx,g.ny,0,g.nx,g.ny,80);
rg.addColorStop(0,'rgba(242,166,0,'+(.5*pulse)+')');rg.addColorStop(1,'rgba(242,166,0,0)');
ctx.fillStyle=rg;ctx.beginPath();ctx.arc(g.nx,g.ny,80,0,7);ctx.fill();
ctx.fillStyle='#fcd34d';ctx.beginPath();ctx.arc(g.nx,g.ny,7,0,7);ctx.fill();
if(!still&&parts.length<170&&Math.random()<.55)spawn();
parts=parts.filter(function(p){var px,py,c;
if(p.t===0&&p.x<g.nx-3){p.x+=(g.nx-p.x)*.012+1.6;p.y+=(g.ny-p.y)*.02;px=p.x;py=p.y;c='rgba(203,213,225,.8)'}
else{p.t+=still?0:p.s;var t=Math.min(Math.max(p.t,.001),1);px=bez(g.nx,(g.nx+g.ex)/2,g.ex,t);
py=bez(g.ny,g.ys[p.lane],g.ys[p.lane],t);c=lanes[p.lane].c}
ctx.globalAlpha=p.t>.9?Math.max(0,(1-p.t)*10):1;ctx.fillStyle=c;ctx.beginPath();ctx.arc(px,py,p.r,0,7);ctx.fill();
ctx.globalAlpha=1;return p.t<1});
if(!still)requestAnimationFrame(frame)}
size();window.addEventListener('resize',size);
if(still){for(var k=0;k<90;k++){spawn();parts[k].t=Math.random()*.9}}
frame();
})();
"""

LOGO = ('<svg viewBox="0 0 26 26" fill="none" aria-hidden="true"><path d="M3 13h7" stroke="#cbd5e1" stroke-width="2" '
        'stroke-linecap="round"/><path d="M10 13c4 0 5-7 12-7M10 13h12M10 13c4 0 5 7 12 7" stroke="url(#lg)" '
        'stroke-width="2" stroke-linecap="round"/><circle cx="10" cy="13" r="2.6" fill="#f2a600"/><defs>'
        '<linearGradient id="lg" x1="10" x2="22" y1="0" y2="0" gradientUnits="userSpaceOnUse"><stop stop-color="#93c5fd"/>'
        '<stop offset="1" stop-color="#f43f5e"/></linearGradient></defs></svg>')


def _gallery(items, folder, ext):
    e = html.escape
    first = items[0]
    tabs = ''.join(
        f'<button type="button" class="{"on" if i == 0 else ""}" data-src="{folder}/{n}.{ext}" data-alt="{e(t)}" '
        f'data-cap="{e(c)}">{e(t)}</button>' for i, (n, t, c) in enumerate(items))
    src = f'{folder}/{first[0]}.{ext}'
    return (f'<div data-gallery class="reveal"><div class="tabs">{tabs}</div>'
            f'<div class="browser"><div class="bar"><i></i><i></i><i></i><span class="url">{src}</span></div>'
            f'<a href="{src}"><img src="{src}" alt="{e(first[1])}" loading="lazy"></a></div>'
            f'<p class="shotcap">{e(first[2])}</p></div>')


def page(f):
    e = html.escape
    a, cpc, w = f['acc'], f['cpc'], f['who']
    n = f['n']
    lanes = json.dumps([{'name': 'Nova Micro', 'w': w['micro'], 'c': '#257de0'},
                        {'name': 'Nova Lite', 'w': w['lite'], 'c': '#f47230'},
                        {'name': 'Nova Pro', 'w': w['pro'], 'c': '#00b894'}], separators=(',', ':'))
    seg = [('Nova Micro', w['micro'], 'var(--micro)'), ('Nova Lite', w['lite'], 'var(--lite)'),
           ('only Nova Pro', w['pro'], 'var(--pro)'), ('no model', w['none'], '#334155')]
    stack = ''.join(f'<span data-w="{v / n * 100:.2f}%" style="background:{c}" title="{e(k)}: {v}"></span>'
                    for k, v, c in seg)
    legend = ''.join(f'<div><i style="background:{c}"></i><span><b>{v}</b> <small>{e(k)}</small></span></div>'
                     for k, v, c in seg)
    steps = ''.join(f'<button type="button" role="tab"><span class="n">{i:02d}</span><b>{e(s[0])}</b></button>'
                    for i, s in enumerate(STEPS, 1))
    panes = ''.join(
        f'<div class="pane" role="tabpanel"><div class="no">STEP {i:02d} / {len(STEPS):02d}</div><h3>{e(t)}</h3>'
        f'<p class="quote">{e(q)}</p>'
        + ''.join(f'<span class="pill">{e(p)}</span>' for p in pills)
        + '<ul class="ev">' + ''.join(f'<li>{e(x)}</li>' for x in ev) + '</ul></div>'
        for i, (_, t, q, pills, ev) in enumerate(STEPS, 1))
    rows = [('Nova Micro', 'var(--micro)', a['Micro'], cpc['Micro'], ''),
            ('Nova Lite', 'var(--lite)', a['Lite'], cpc['Lite'], ''),
            ('Nova Pro', 'var(--pro)', a['Pro'], cpc['Pro'], ''),
            ('Router (frozen)', 'var(--router)', f['router_acc'], cpc['Router'], '<span class="tag">replayed</span>')]
    trs = ''.join(
        f'<tr{" class=active" if tag else ""}><td><span class="m"><i style="background:{c}"></i>{e(name)}{tag}</span>'
        f'</td><td><span class="acc"><span>{acc:.1%}</span><span class="t"><span class="f" data-w="{acc * 100:.1f}%" '
        f'style="background:{c}"></span></span></span></td><td class="n">${v:.3f}</td></tr>'
        for name, c, acc, v, tag in rows)
    trs += ('<tr><td><span class="m"><i style="background:#9c9c9c"></i>Hindsight best routing'
            '<span class="tag dim">descriptive</span></span></td><td class="n" style="color:var(--dim)">—</td>'
            f'<td class="n">${cpc["Best"]:.3f}</td></tr>')
    rigor = ''.join(f'<div class="card"><h3>{e(t)}</h3><p>{e(x)}</p></div>' for t, x in RIGOR)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AgentRoute: a cost-aware agentic router for financial QA on Amazon Bedrock</title>
<meta name="description" content="A cost-aware agentic router for financial question answering on Amazon Bedrock, built end to end by Manisha Shah.">
<meta name="theme-color" content="#060914">
<meta property="og:title" content="AgentRoute: cost-aware agentic routing on Amazon Bedrock">
<meta property="og:description" content="Learned routing across Nova Micro, Lite and Pro, a sealed held-out study, and a serverless AWS deployment.">
<meta property="og:image" content="media/explainer-poster.png">
<link rel="preload" href="assets/geist-latin.woff2" as="font" type="font/woff2" crossorigin>
<style>{CSS}</style></head><body>
<nav class="top"><div class="wrap"><a class="brand" href="#top">{LOGO}AgentRoute</a><div class="links">
<a href="#why">Why</a><a href="#film">Film</a><a href="#route">How it routes</a><a href="#results">Results</a>
<a href="#architecture">Architecture</a><a class="gh" href="{REPO}">GitHub</a></div></div></nav>

<header class="hero" id="top">
<canvas id="flow" aria-hidden="true" data-lanes='{lanes}'></canvas>
<div class="lanes" aria-hidden="true"><span>Nova Micro</span><span>Nova Lite</span><span>Nova Pro</span></div>
<div class="wrap">
<div class="ticker"><span class="live">ROUTER</span><span class="rule">p(correct) ≥ 0.75 → cheapest model</span>
<span class="hi">{n} held-out questions</span></div>
<h1>Not every question needs the <span class="grad">biggest model.</span></h1>
<p class="lede">AgentRoute predicts, <b>before the call</b>, which Amazon Nova model will answer a financial question
correctly, sends it to <b>the cheapest one likely to be right</b>, and checks the answer. Built end to end on Amazon
Bedrock, from raw data to a tested serverless stack.</p>
<div class="btns"><a class="primary" href="#film">▶ Watch the 74-second film</a><a class="ghost" href="{REPO}">View the
code</a></div>
</div><div class="scrollhint">SCROLL</div></header>

<section id="why"><div class="wrap">
<div class="split">
<div class="reveal"><div class="eyebrow">The opportunity</div>
<h2>Most questions don't need the premium model.</h2>
<p class="lead">On {n} held-out FinQA questions, Nova Pro costs <b>about {f['ratio']:.0f} times</b> as much per correct
answer as Nova Lite. Yet a cheaper Nova model answered <b>{f['cheaper']} of the {f['solvable']}</b> questions that any
model solved. Knowing which ones in advance is the whole game.</p></div>
<div class="card reveal"><div class="meta"><span>cheapest model that got it right</span><span>n = {n}</span></div>
<div class="stack">{stack}</div><div class="legend">{legend}</div>
<div class="cap">Perfect routing in hindsight would cut cost per correct answer by <b>{f['ceiling']:.0%}</b>
(descriptive ceiling).</div></div>
</div>
<div class="stats reveal">
<div class="stat"><div class="v">{f['ratio']:.0f}×</div><div class="k">Pro vs Lite cost per correct answer</div></div>
<div class="stat"><div class="v">{f['cheaper']}</div><div class="k">of {f['solvable']} solvable questions a cheaper model got right</div></div>
<div class="stat"><div class="v am">{f['ceiling']:.0%}</div><div class="k">hindsight savings ceiling</div></div>
<div class="stat"><div class="v ok">{f['captured']:.1%}</div><div class="k">lower cost per correct vs always-Pro</div></div>
<div class="stat"><div class="v ok">{f['diff_pp']:+.2f}<small style="font-size:.5em"> pp</small></div><div class="k">accuracy vs Nova Pro (replayed)</div></div>
<div class="stat"><div class="v">${f['spend']:.2f}</div><div class="k">estimated Bedrock spend, all experiments</div></div>
</div>
<p class="footnote">Costs are list-price estimates from logged tokens; billing reconciliation is pending. The router was
frozen before the held-out set was unsealed.</p>
</div></section>

<section id="film"><div class="wrap">
<div class="reveal"><div class="eyebrow">The film</div><h2>AgentRoute in 74 seconds.</h2>
<p class="lead">The problem, the routing decision, the AWS deployment and the results, narrated with an ElevenLabs voice.</p></div>
<div class="player reveal"><video controls preload="metadata" playsinline poster="media/explainer-poster.png">
<source src="media/agentroute-explainer.mp4" type="video/mp4"></video></div>
</div></section>

<section id="route"><div class="wrap">
<div class="reveal"><div class="eyebrow">How one request is routed</div><h2>Eight steps, no peeking.</h2>
<p class="lead">Only what is known <b>before the call</b> is used. Labels, reasoning programs, retrieval ranks and
post-call telemetry never enter the router.</p></div>
<div class="walk reveal"><div class="steps" role="tablist">{steps}</div>
<div class="stage">{panes}<span class="prog"></span></div></div>
</div></section>

<section id="results"><div class="wrap">
<div class="reveal"><div class="eyebrow">Results on a sealed test set</div>
<h2>Pro-level accuracy, <span class="grad">for less.</span></h2>
<p class="lead">Frozen before the {n}-question held-out set was opened; nothing was tuned on it. The router matched
Nova Pro's accuracy ({f['diff_pp']:+.2f} pp, 95% CI {f['diff_ci'][0]:.2f} to {f['diff_ci'][1]:.2f}) and was
<b>{f['captured']:.1%} cheaper per correct answer</b> (95% CI {f['ci'][0]:.1%} to {f['ci'][1]:.1%}).</p></div>
<div class="tablewrap reveal"><table class="router"><tr><th>Model</th><th>Held-out accuracy</th>
<th>USD per 1,000 correct</th></tr>{trs}</table></div>
<div class="callout">
<div class="card reveal"><h3>Difficulty prediction is the lever</h3><p>Pre-call difficulty signals on FinQA are weak,
so the router protected quality by keeping {f['to_pro']} of {f['live_n']} live requests on Pro and sending
{f['to_lite']} to Lite.</p></div>
<div class="card reveal"><h3>Wider price tiers widen the gap</h3><p>The three Nova tiers sit close together. Routing
across Nova, Claude and Fable is where the {f['ceiling']:.0%} ceiling turns into realised savings.</p></div>
<div class="card reveal"><h3>Measured live, end to end</h3><p>p50 {f['p50']:,.0f} ms and p95 {f['p95']:,.0f} ms through
the deployed stack; {f['slow']} requests form a slow group {f['slow_gap'] / 1000:.1f} s above the rest, consistent with
one retry backoff.</p></div>
</div>
<div style="margin-top:56px">{_gallery(CHARTS, 'charts', 'svg')}</div>
</div></section>

<section id="architecture"><div class="wrap">
<div class="reveal"><div class="eyebrow">Architecture</div><h2>Serverless, on AWS.</h2>
<p class="lead">Seven draw.io diagrams with the official AWS Architecture Icons. Every resource matches the deployed
SAM template. Tap a diagram to open it full size.</p></div>
{_gallery(DIAGRAMS, 'architecture', 'png')}
</div></section>

<section id="rigor"><div class="wrap"><div class="rigor reveal">
<div class="eyebrow">Engineering practices</div><h2>Built like it matters.</h2>
<p class="lead">Leakage controls, a single look at the test set, money that is reserved before it is spent, and
production habits in staging.</p>
<div class="rgrid">{rigor}</div>
<div class="next"><div><b>Wider price tiers</b>Claude and Fable next to Nova (Claude access on Bedrock is pending for
this account).</div><div><b>Stronger difficulty features</b>More pre-call signal from the question, table and
document.</div><div><b>Validator-driven escalation</b>Cheap model first; escalate when the validator flags the
answer.</div></div>
</div></div></section>

<footer><div class="wrap"><span>Built by Manisha Shah · Data: FinQA (Chen et al., EMNLP 2021) · Geist fonts (OFL)</span>
<span>Every number is generated from committed run files by
<a href="{REPO}/blob/main/docs/site/build_site.py">build_site.py</a> · <a href="{REPO}/blob/main/docs/MODEL_CARD.md">Model
card</a> · <a href="{REPO}">GitHub</a></span></div></footer>
<script>{JS}</script>
</body></html>
"""


def main():
    out = ROOT / 'docs' / 'index.html'
    out.write_text(page(facts()), encoding='utf-8')
    (ROOT / 'docs' / '.nojekyll').write_text('', encoding='utf-8')
    print('wrote', out.relative_to(ROOT))


if __name__ == '__main__':
    main()
