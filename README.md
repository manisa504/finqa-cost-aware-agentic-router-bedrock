# AgentRoute — AWS Cost-Aware Agent Router
Owner: Manisha Shah | Senior Data Scientist / ML Engineer

AgentRoute asks whether a learned router can send each financial question (FinQA) to the cheapest Amazon Bedrock
model that answers it correctly, so that cost per correct answer drops without losing quality.

## Result: a pre-registered negative result
On 477 held-out questions, the frozen policy learned(0.75) was compared with always using Amazon Nova Pro, on
identical recorded responses (paired replay) and in a separate live run.

| Gate (pre-registered) | Needed | Result |
|---|---|---|
| G1 cost per correct answer (replayed) | ≥ 30% lower than Pro | **2.1% lower** (95% CI 0.9% to 3.5%): FAIL |
| G2 accuracy (replayed) | lower 95% bound > −2 pp | **−0.21 pp** (CI −0.65 to 0.00): PASS |
| G3 p95 latency (measured live) | ≤ 1.2 × Pro | **3,044 ms vs 840 ms**: FAIL |

Why the router saved so little:
- The success predictors are only weakly informative (Brier slightly below the base-rate baseline).
- Nova Pro is the only model near the quality bar: held-out accuracy is Micro 0.289, Lite 0.541 and Pro 0.673 (matrix, grader).
- So the validation-selected policy sends almost everything to Pro: live, 463 of 477 requests went to Pro and 14 to Lite.

The verdict is **failed**. Following the pre-registration, nothing was retuned on held-out.

Details: [docs/MODEL_CARD.md](docs/MODEL_CARD.md) · [runs/06/report.md](runs/06/report.md) ·
[docs/REPRODUCE.md](docs/REPRODUCE.md) · [docs/RUNBOOK.md](docs/RUNBOOK.md) · [PROGRESS.md](PROGRESS.md)

## What was built
- **Data:** a leakage-safe FinQA pipeline. Splits are grouped by company-year (train 1,000 / validation 500 / held-out 500). The grader has frozen unit rules.
- **Benchmark:** a Bedrock harness with budget reservations, an fsynced journal, resume without rebilling, and refusal of uncertain calls.
- **Models:** per-model success predictors (logistic and boosted trees, grouped CV, Platt calibration). A label-free answer validator. 32 routing policies selected on validation.
- **Study:** a sealed held-out study with pre-registered gates, a paired company-year bootstrap, and a live run.
- **AWS staging:** a SAM stack with an IAM-auth async API, Lambda, Step Functions, DynamoDB conditional budget, private S3 and alarms. It was deployed, checked (smoke, security, timeout, alarms, rollback) and torn down. Promotion is blocked because the study failed.
- **Handoff:** a Streamlit dashboard, a static summary and a three-minute demo, all built from recorded runs.

Estimated Bedrock spend for all experiments is about $2.66 at list price. Billing reconciliation is pending.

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
