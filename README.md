# AgentRoute: a cost-aware agentic router for financial QA on Amazon Bedrock
Owner: Manisha Shah | Senior Data Scientist / ML Engineer

**[Project site](https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/)** ·
**[1-minute explainer video](docs/media/agentroute-explainer.mp4)** · **[Model card](docs/MODEL_CARD.md)** ·
**[Held-out report](runs/06/report.md)**

AgentRoute answers numerical questions about company financial reports (FinQA) and decides, before each call, which
Amazon Bedrock model should answer. Calibrated predictors estimate each model's chance of getting the question right
from the question, table and text alone. A policy then picks the cheapest model likely to be right within the
budget and deadline, and a label-free validator checks the answer. The project covers the whole path: a leakage-safe
data pipeline, live data collection on three Nova models, learned routing, a sealed held-out evaluation, and a
serverless AWS deployment that was tested live and torn down clean.

[![AgentRoute explainer video, one minute](docs/media/explainer-poster.png)](https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/#video)

## Why route at all
On the 477 held-out questions, Nova Pro costs about 11 times as much per correct answer as Nova Lite. Most
questions do not need it: a cheaper Nova model answered 276 of the 360 questions that any model solved.

![Cheapest Nova model that answered each held-out question correctly](docs/charts/01-cheapest-correct-model.svg)

![Cost per correct answer by model, router and hindsight-best routing](docs/charts/02-cost-per-correct.svg)

If a router could see that in advance, it would keep Pro's quality at a fraction of its cost. AgentRoute measures
how much of that saving a router can capture when it may use only what is known before the call.

## What was built
- **Data pipeline:** about 2,000 FinQA questions, prepared so that reference answers can never leak into prompts or
  router features. Splits are grouped by company-year so that no company-year appears in two splits (train 1,000 /
  validation 500 / held-out 500). The grader has frozen unit rules.
- **Live data collection:** every question was run on three Bedrock models (Nova Micro, Lite and Pro), with budget
  reservations, a crash-safe journal and resume without rebilling.
- **Learned routing:** per-model success predictors (logistic and boosted trees, grouped cross-validation, Platt
  calibration), a label-free answer validator, and 32 routing policies compared on validation, then frozen.
- **Serverless deployment:** an authenticated async API, Lambda, Step Functions, a DynamoDB budget ledger with
  conditional writes, private S3 and CloudWatch alarms. It passed smoke, security, failure-injection and rollback
  tests, then was torn down clean.
- **Handoff:** a Streamlit dashboard, a static summary, a three-minute demo, a model card, a runbook, seven
  architecture diagrams and a one-minute explainer video.

## How one request is routed
1. **Load:** the request is parsed with exact keys and size limits. Financial text is treated as data, never executed.
2. **Claim:** a conditional DynamoDB write claims the task, so a duplicate event exits without calling a model.
3. **Features:** statistics of the question, table and text. Labels, reasoning programs, retrieval ranks and
   post-call telemetry never enter the router.
4. **Predict:** each model's calibrated probability of answering correctly.
5. **Decide:** the frozen policy, learned(0.75), sends the question to the cheapest model whose estimate is at least
   0.75, otherwise to Pro, and skips any model that cannot meet the deadline or budget.
6. **Reserve:** the worst-case cost is reserved in the ledger before the call.
7. **Call and validate:** Bedrock Converse at temperature 0; the validator checks schema, unit cue and one-step
   arithmetic support, and marks doubtful answers low-confidence or abstains.
8. **Settle:** the unused reservation is refunded and the result is written once.

## Results on a sealed 477-question test set
The router was frozen before the held-out set was unsealed, and nothing was tuned on it.

- **Quality held:** the frozen router matched Nova Pro's accuracy within 0.21 pp (replayed on identical responses).
- **A 79% savings ceiling:** a cheaper Nova model answered 276 of 360 solvable questions correctly. Routing each
  question to the cheapest correct model would cut cost per correct answer by 79% versus always using Pro. This is a
  hindsight upper bound (descriptive only; never used to tune the router).
- **Key finding: difficulty prediction is the lever.** Routing from the question alone captured 2.1% lower cost per
  correct answer (95% CI 0.9% to 3.5%). Pre-call difficulty signals are weak, so the router kept 463 of 477 live
  requests on Pro (14 to Lite) to protect quality. Stronger pre-call features and wider price tiers (for example Nova
  vs Claude vs Fable) are what turn the 79% ceiling into realised savings.

![Accuracy by model and router](docs/charts/03-accuracy.svg)

![Savings ceiling versus savings captured](docs/charts/04-savings-ceiling.svg)

![Where the live router sent requests](docs/charts/05-live-routing.svg)

| Measure | Router vs always-Pro |
|---|---|
| Cost per correct answer (replayed) | **2.1% lower** (95% CI 0.9% to 3.5%) |
| Accuracy difference (replayed) | **−0.21 pp** (95% CI −0.65 to 0.00) |
| p95 latency (measured live, end to end) | **3,044 ms** vs **840 ms** for a single Pro call |

Held-out accuracy by model: Micro 0.289, Lite 0.541, Pro 0.673 (matrix, grader). Estimated Bedrock spend for every
experiment is about $2.66 at list price; billing reconciliation is pending.

The live p95 includes a slow group of requests consistent with one retry backoff. The live run did not log attempts,
so the cause is unconfirmed; attempt logging was added afterwards.

![Live latency distribution](docs/charts/06-live-latency.svg)

The predictors beat the base rate only narrowly (Brier score), which is why the policy rarely trusted a cheaper
model. Reliability plots: [models/04/](models/04/). Every chart is computed from committed run files by
[docs/charts/make_charts.py](docs/charts/make_charts.py), and a test regenerates them to prove it.

## Architecture
Drawn in draw.io with the official AWS Architecture Icons. Sources: [docs/architecture/](docs/architecture/)
(`.drawio`; each PNG also embeds its diagram, so it opens for editing in draw.io). Regenerate with
`scripts/render_diagrams.sh`.

### 1. End-to-end system
The local ML pipeline collects labels from Amazon Bedrock, trains and freezes the router, and deploys it as a
serverless stack.
![End-to-end system](docs/architecture/01-system-overview.png)

### 2. Serverless request path
An IAM-authenticated async API: submit returns 202, a Step Functions Standard workflow routes the task, and the
client polls for status.
![Serverless request path](docs/architecture/02-serverless-request-path.png)

### 3. One routing decision
Inside the Route Lambda: pre-call features, calibrated success predictors, then a budget- and deadline-aware policy,
the model call and a label-free validator.
![Routing decision](docs/architecture/03-routing-decision.png)

### 4. Budget ledger and idempotency
DynamoDB conditional writes handle duplicate submissions, duplicate events and concurrent budget races.
![Budget ledger and idempotency](docs/architecture/04-budget-ledger-idempotency.png)

### 5. Security and observability
Least-privilege roles, a private TLS-only bucket, redacted logs and three CloudWatch alarms.
![Security and observability](docs/architecture/05-security-observability.png)

### 6. Deploy, verify and tear down
An AWS SAM deployment, five live checks, and a teardown that scans for leftover resources.
![Deploy, verify and tear down](docs/architecture/06-deploy-verify-teardown.png)

### 7. Data collection and billing reconciliation
Every Bedrock call is reserved, journaled and costed; billed usage is reconciled separately from the estimates.
![Data collection and billing reconciliation](docs/architecture/07-data-collection-billing.png)

## Engineering practices
- **No leakage by construction:** prompts and router features are built from an allowlist of fields, and a sentinel
  test proves that answer fields cannot reach them.
- **One look at the test set:** the held-out split stayed sealed until the frozen policy unsealed it once
  (policies/heldout_seal.json). All model outcomes for a question stay in one split.
- **Money is reserved before it is spent:** every paid call reserves its worst case first, stops on an unknown price,
  and resumes from a journal without paying twice. Estimated cost and billed cost are kept separate.
- **Every number is reproducible:** run files are committed, outputs rebuild byte for byte, and the docs, dashboard,
  charts and video read their numbers from the same data layer, with tests that fail if prose and data disagree.
- **Production habits in staging:** IAM-only API access, least-privilege roles, a private bucket, redacted logs,
  alarms, a tested rollback, and a teardown that measures leftovers. Promotion is gated in code
  (deploy.check_promotion).

Details: [docs/MODEL_CARD.md](docs/MODEL_CARD.md) · [runs/06/report.md](runs/06/report.md) ·
[docs/REPRODUCE.md](docs/REPRODUCE.md) · [docs/RUNBOOK.md](docs/RUNBOOK.md) · [PROGRESS.md](PROGRESS.md)

## Future work
- **Wider price tiers:** add Claude and Fable models next to Nova. Claude access on Bedrock is pending for this account.
- **Stronger pre-call features:** better difficulty signals from the question, the table and the document, so the
  router can confidently send easy questions to cheaper models.
- **Validator-driven escalation:** try a cheap model first and escalate when the validator flags its answer.

## Quick start
```bash
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dashboard.txt
.venv/bin/python -m unittest discover -s tests                    # offline; no paid calls
.venv/bin/python -m src.agentroute.demo                           # three-minute demo from recorded runs
.venv/bin/streamlit run app/dashboard.py                          # dashboard (local)
.venv/bin/python -m src.agentroute.dashboard_data --out runs/08   # dashboard.json + summary.html
.venv/bin/python docs/charts/make_charts.py                       # README and site charts
scripts/render_diagrams.sh                                        # architecture diagrams (draw.io CLI)
.venv/bin/python docs/video/make_video.py                         # explainer video (macOS: say, Chrome, ffmpeg)
scripts/fresh_check.sh                                            # fresh-copy check
```
Use Python 3.11 or newer (`.venv` is 3.12). Nothing in the test suite calls AWS or pays for a model call.

## Layout
| Path | Purpose |
|---|---|
| `specs/` | Roadmap and one accepted spec per milestone (00–08) |
| `PROGRESS.md` | Status and a dated log of every milestone, with commands and results |
| `src/agentroute/` | Library: data, grader, bench, features, train, validator, policy, replay, study, AWS handlers, deploy, dashboard |
| `tests/` | Offline unittest suite |
| `runs/` | Committed run records (attempts, tasks, reports, AWS evidence). Response text stays local |
| `policies/`, `models/04/` | Frozen policy, held-out seal, predictor metrics and calibration |
| `infra/template.json` | SAM template (staging only) |
| `app/dashboard.py` | Streamlit dashboard |
| `docs/` | Project site, model card, reproduce guide, runbook, architecture diagrams, charts, video |

## Data rules
FinQA supplies the questions, report context and reference answers. The Bedrock measurements (tokens, latency,
correctness, cost) were produced by this project. Answer fields (`qa.answer`, `qa.exe_ans`, `qa.program`,
`qa.gold_inds`) never enter prompts or router features. The held-out split was sealed until the frozen policy
unsealed it once (policies/heldout_seal.json).

Source: Chen et al., *FinQA: A Dataset of Numerical Reasoning over Financial Data* (EMNLP 2021),
https://github.com/czyssrs/FinQA. The licence is in `data/FINQA_LICENSE.txt`.
