# 08 | Dashboard and handoff | Accepted

## User outcome and decision supported
- A reviewer (hiring manager, DS/MLE peer) can open one dashboard and see what the router cost, how good it was,
  where it failed and how it was run, all from measured logs. Then they can read a model card, rerun everything
  from a fresh copy, and follow a three-minute demo.
- Decision supported: is the project's claim, a **negative result** (06 failed G1 cost and G3 latency; G2
  quality passed), clear, honest and reproducible?

## Dependencies and evidence from previous phase
Committed, measured inputs:
- runs/03-dev-{train,validation}: attempts, tasks and run.json (Nova matrix).
- runs/06-heldout-matrix and runs/06-heldout-live: attempts, live.jsonl and run.json.
- runs/06: gates.json, replay.json and report.md.
- runs/07-aws/*.json: deploy, smoke, security, ops, rollback and teardown evidence.

Other inputs:
- models/04: metrics.json, reliability.json and the SVGs (calibration). policies/05: comparison.json and policy.json.
- PROGRESS.md: billing status. 03/06/07 billing is still pending, with daily rechecks.

Local facts:
- Streamlit is not installed.
- The raw FinQA files (data/finqa/*.json) are git-ignored. Four tests skip without them.
- The joblib models (build/04/04.2) are git-ignored, so they are rebuilt from outcomes by `train`.
- Model responses (responses.jsonl, router_results.jsonl) are git-ignored, so the demo must use committed fields, or local files when present.

Facts the dashboard must show:
- The frozen learned(0.75) policy never escalated on held-out (escalation rate 0.0). Live, it sent 463 of 477 requests to Pro.
- Claude is blocked (AWS case open).
- SageMaker (04 phase L) and any production deployment were not run.

## In scope / excluded
In scope:
- `src/agentroute/dashboard_data.py`: a stdlib data layer that reads only committed run files and returns tidy rows. It is tested offline.
- `app/dashboard.py`: a thin Streamlit app over that layer, with pages Overview, Cost and quality, Calibration, Latency, Coverage and failure slices, and Operations (07).
- `python -m src.agentroute.demo`: a three-minute terminal demo of success, escalation and abstention from recorded traces. It makes no model calls.
- docs/MODEL_CARD.md, docs/REPRODUCE.md (fresh copy to report), docs/RUNBOOK.md (rollback and teardown, linking 07), docs/LIMITATIONS.md (or a section of the model card), and README.md (project summary and one-command quick start).
- A fresh-copy check script: `scripts/fresh_check.sh` clones the repo into a temp dir, makes a venv, installs the pins, runs the suite and builds the dashboard data.

Excluded:
- New model calls, AWS calls or retraining. Any change to the frozen policy, gates or thresholds. New performance claims beyond the logged runs.
- Hosting the dashboard publicly (it is local only), and any SEC or other dataset.

## Inputs and outputs
- **Data layer** (all numbers are recomputed from run files, never typed in):
  - `load_all(root) → {'tasks': [...], 'gates': {...}, 'live': [...], 'ops': {...}, 'calibration': {...}}`.
  - Task row: `{split, task_id, model, outcome, correct, strict_correct, cost_usd, latency_ms, declared_unit, company_year}`. Matrix latencies are all measured, so the label sits on the section (`kind`), not on each row. Evidence type, answer type and question length are joined from raw FinQA only when data/finqa is present.
  - Every metric shown carries its source file and a label: measured, replayed or estimated (USD).
- **Dashboard pages:**
  - Overview: verdict and gates with CIs, plus the not-executed list.
  - Cost and quality: per model and policy, accuracy and cost per correct, by split.
  - Calibration: reliability per model (from 04) with Brier and ECE.
  - Latency: p50/p95, measured vs replayed kept apart, plus the live distribution (the bimodal G3 finding).
  - Coverage and failure slices: accuracy by answer type (percent, number, yes/no), table vs text evidence, question length, and abstentions or validator rejections.
  - Operations: 07 evidence, plus billing status (estimated vs billed, kept separate).
- **Demo:** three recorded cases, chosen by a fixed rule (the first by sorted id):
  1. **success:** a held-out live request answered correctly by a cheap model;
  2. **abstention:** a held-out live `abstained` request;
  3. **escalation:** the frozen policy never escalates, so this case replays a 05 *cascade* candidate on recorded validation traces, labelled "not the frozen policy".

  Each case shows the question, the models called, the cost, the validator verdict and the outcome. Text is shown only from local files; without them the demo prints ids and fields.
- **Model card:** the predictors (04.2) and the policy (05.1): intended use, data and splits, metrics (validation and held-out, labelled), calibration, cost, limitations, ethical and financial-use caveats, and versions and hashes.

## Design
- **Data layer first:** the logic sits in a stdlib module with unit tests. Streamlit only draws, so the numbers are testable without Streamlit.
- **Alternative considered:** a static HTML report (stdlib, inline SVG) needs no new dependency, opens on a phone and can be published as a private artifact. But the roadmap names Streamlit, and an interactive app is what reviewers expect. Decision 1 below.
- **Pins:** streamlit (and its dependencies) go in a separate requirements-dashboard.txt, so the core and Lambda pins stay unchanged.

## Risks, failure handling, cost ceiling and rollback
- **Honesty:**
  - Every chart labels measured vs replayed vs estimated.
  - Billing shows "pending" until it is reconciled.
  - Held-out numbers appear only as the pre-registered 06 results.
  - No sliced held-out result is used to suggest a better policy. Slices are descriptive and say so.
- **Missing inputs:** a missing run file shows "not available (path)", never a zero. The data layer raises on a schema mismatch.
- **Leakage:** the demo and dashboard never feed labels to a router. Labels appear only as outcomes.
- **Fresh copy:**
  - Raw FinQA is not in Git, so the fresh check runs the suite with the four real-data tests skipped (and says so).
  - It then rebuilds the dashboard data from committed runs. `download_finqa.py` and `train` are listed as optional full-rebuild steps.
- **Cost:** $0. No AWS or model calls. Billing checks (07-L8, 03/06) stay separate.
- **Rollback:** docs only. The 07 stack is torn down, and RUNBOOK.md links the redeploy and teardown commands.

## Acceptance matrix
| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 08-A | committed runs | load_all | rows for 03 train/val, 06 matrix and 06 live; counts equal the run.json counts (1,428 x 3 dev; 477 x 3 matrix; 477 live); every metric labelled with a source and a kind | test_dashboard_data (offline) | tests |
| 08-B | data layer | headline metrics | they equal the committed reports exactly: 06 gates (G1 reduction 0.02106, G2 Δ −0.0021, G3 p95 3044 vs 840 ms), 05 validation selection, 03 per-model accuracy | test_dashboard_data::test_matches_reports | tests |
| 08-C | a missing or corrupt run file | load_all | "not available" for that section; no zeros; schema mismatch raises | test_dashboard_data::test_missing | tests |
| 08-D | slices | by outcome, declared unit, company-year and models-correct-per-task (coverage) | descriptive only; each slice states n; slices with n < 20 are flagged | test_dashboard_data::test_slices | tests |
| 08-E | demo | run with and without local response files | three cases (success, abstention, escalation) by the fixed rule; escalation labelled non-frozen; no model or AWS calls (fake guards) | test_demo (offline) | tests |
| 08-F | Streamlit app | `streamlit run app/dashboard.py` (headless smoke) | every page renders without exceptions (Streamlit AppTest) | test_dashboard_app (skips if Streamlit is absent; required in fresh_check) | tests |
| 08-G | docs | review | model card, reproduce, runbook, limitations and README exist; every number in them comes from a run file (a test checks the key numbers); the not-executed list covers Claude, SageMaker, prod, SEC data and pending billing | test_docs::test_handoff_docs | tests |
| 08-H | a fresh copy | scripts/fresh_check.sh | clone, venv, pinned install, suite OK (real-data tests skipped, and stated), dashboard data built, app smoke OK | fresh_check.sh | runs/08/fresh_check.txt |
| 08-I | regression | full suite | all earlier tests pass on 3.12 and 3.11 | unittest discover | PROGRESS.md |

## Ordered tasks
1. Tests 08-A to 08-E and 08-G first (red). Then dashboard_data.py, demo.py and the docs.
2. Add requirements-dashboard.txt, then app/dashboard.py and 08-F.
3. Write fresh_check.sh and run it (08-H). Then the full suite, commit, and stop for review.

## Decisions (at most 3, one line each: question | options | recommendation)
1. Dashboard technology | Streamlit (roadmap; new pinned dependency) / static HTML report (stdlib, phone-friendly, private artifact) | **Streamlit** for the reviewer app; the stdlib data layer also writes a static summary HTML for phone viewing.
2. Escalation in the demo, since the frozen policy never escalates | replay a 05 cascade candidate on recorded validation traces, labelled non-frozen / show success and abstention only | **replay the cascade, labelled**: real recorded responses and no new calls, while stating that the frozen policy does not escalate.
3. Fresh-copy check without raw FinQA | skip the four real-data tests and say so / download FinQA in the check (network, ~30 MB) | **skip and state it**, with download listed as an optional full rebuild; the committed runs carry all reported numbers.

## Change log
- 2026-12-20: drafted.
- 2026-12-20: accepted with decisions 1-3 as recommended (Streamlit plus a static HTML summary; labelled cascade replay for escalation; fresh check skips the real-data tests and says so). Slices use fields in committed runs only (outcome, declared unit, company-year, coverage); evidence type and question length need raw FinQA, so they are shown only when data/finqa is present.
- 2026-12-20 (REVIEW 08 fixes): task-row wording aligned with the code (G3); headline prose computed from data and study.py gate constants (G1); raw-data slices and a live status-by-validator-flag slice added (G2); a corrupt line raises DataError (G5). No threshold changed.
- 2026-12-20 (framing, Manisha): the docs present the project as a portfolio build of a cost-aware agentic router. The gates are described as self-set stretch targets, and a descriptive hindsight savings ceiling (79%) is reported. Thresholds, verdict and evidence are unchanged; nothing was retuned.
