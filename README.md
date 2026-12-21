# AgentRoute: a cost-aware agentic router for financial QA on Amazon Bedrock
Owner: Manisha Shah | Senior Data Scientist / ML Engineer

AgentRoute sends each financial question to the cheapest Amazon Bedrock model that can answer it correctly. Before
any model is called, learned success predictors estimate each model's chance of answering correctly. A policy that
respects a budget and a deadline then picks the model, and a label-free validator checks the answer. The system was
built end to end, from raw data to a tested serverless deployment on AWS:

- **Data pipeline:** about 2,000 FinQA questions, prepared so that reference answers can never leak into prompts or
  router features. Splits are grouped by company-year so that no company-year appears in two splits. The grader has
  frozen unit rules.
- **Live data collection:** every question was run on three Bedrock models (Nova Micro, Lite and Pro), with budget
  reservations, a crash-safe journal and resume without rebilling.
- **Learned routing:** per-model success predictors (logistic and boosted trees, grouped cross-validation, Platt
  calibration), a label-free answer validator, and 32 routing policies compared on validation, then frozen.
- **Serverless deployment:** an authenticated async API, Lambda, Step Functions, a DynamoDB budget ledger with
  conditional writes, private S3 and CloudWatch alarms. It passed smoke, security, failure-injection and rollback
  tests, then was torn down clean.
- **Handoff:** a Streamlit dashboard, a static summary, a three-minute demo, a model card and a runbook.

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

## Results on a sealed 477-question test set
- **Quality held:** the frozen router matched Nova Pro's accuracy within 0.21 pp (replayed on identical responses).
- **A 79% savings ceiling:** a cheaper Nova model answered 276 of 360 solvable questions correctly. Routing each
  question to the cheapest correct model would cut cost per correct answer by 79% versus always using Pro. This is a
  hindsight upper bound (descriptive only; never used to tune the router).
- **Key finding: difficulty prediction is the lever.** Routing from the question alone captured 2.1% lower cost per
  correct answer (95% CI 0.9% to 3.5%). Pre-call difficulty signals are weak, so the router kept 463 of 477 live
  requests on Pro (14 to Lite) to protect quality. Stronger pre-call features and wider price tiers (for example Nova
  vs Claude vs Fable) are what turn the 79% ceiling into realised savings; see Future work below.

Held-out accuracy by model: Micro 0.289, Lite 0.541, Pro 0.673 (matrix, grader). Estimated Bedrock spend for every
experiment is about $2.66 at list price; billing reconciliation is pending.

## Held-out measurements
The router was frozen before the held-out set was unsealed, and nothing was tuned on it.

| Measure | Router vs always-Pro |
|---|---|
| Cost per correct answer (replayed) | **2.1% lower** (95% CI 0.9% to 3.5%) |
| Accuracy difference (replayed) | **−0.21 pp** (95% CI −0.65 to 0.00) |
| p95 latency (measured live, end to end) | **3,044 ms** vs **840 ms** for a single Pro call |

The live p95 includes a slow group of requests consistent with one retry backoff (see the model card). The AWS
deployment runs at staging; promotion is gated in code (deploy.check_promotion).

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
scripts/fresh_check.sh                                            # fresh-copy check
```
Use Python 3.11 or newer (`.venv` is 3.12).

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
| `docs/` | Model card, reproduce guide, runbook, milestone walkthroughs |

## Data rules
FinQA supplies the questions, report context and reference answers. The Bedrock measurements (tokens, latency,
correctness, cost) were produced by this project. Answer fields (`qa.answer`, `qa.exe_ans`, `qa.program`,
`qa.gold_inds`) never enter prompts or router features. The held-out split was sealed until the frozen policy
unsealed it once (policies/heldout_seal.json).

Source: Chen et al., *FinQA: A Dataset of Numerical Reasoning over Financial Data* (EMNLP 2021),
https://github.com/czyssrs/FinQA. The licence is in `data/FINQA_LICENSE.txt`.
