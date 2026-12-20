# 04 | Train and calibrate success predictors | Accepted
User outcome and decision supported: for each model, a calibrated estimate P(correct | question) made before any call. These estimates feed the routing policy in 05. The decision this supports is whether pre-call features predict success well enough to route at all. A model no better than the per-model base rate is a valid, reportable negative result.

## Dependencies and evidence from previous phase
- 03 outcomes (all-Nova swap; Claude deferred): runs/03-dev-train/tasks.jsonl (946 tasks × 3 models) and runs/03-dev-validation/tasks.jsonl (482 × 3). Grader 02.2, prompt v1.
- Splits: data/splits/split_manifest.json (rules 01.2). Request text: data/finqa via `load_split_context` (sha-checked) and `project_request`.
- Facts (train): 123 company-year groups (max 20, median 6 tasks). Base rates: Micro 0.293, Lite 0.573, Pro 0.666.
- Outcome patterns (Micro, Lite, Pro) on train: all wrong 248; all right 236; Lite+Pro 246; Pro only 120; Lite only 55; Micro+Pro 28; Micro only 8; Micro+Lite 5. Routing headroom sits mostly between Lite and Pro (175 tasks where exactly one of them is right).
- Temperature 0 is not fully deterministic (Micro: 22 vs 21 of 47 across two pilot runs). Labels carry this noise.

## In scope / excluded
In scope:
- Pre-call feature extraction.
- Per-model logistic regression and gradient-boosted trees.
- Nested group cross-validation and calibration.
- Metrics, reliability tables and plots, feature ablations.
- A descriptive cost curve from development traces.
- Versioned artifacts and a prediction-parity fixture.

Excluded:
- Policy selection and thresholds (05).
- Any use of validation outcomes (reserved for 05 policy selection; see Decision 1).
- Held-out (sealed until 06).
- New model calls.
- SageMaker (phase L below, separate approval).

## Inputs and outputs
Inputs:
- `--outcomes runs/03-dev-train/tasks.jsonl`. Label = `correct` (grader primary). Abstain and error count as 0; `strict_correct` is reported only.
- `--data data/finqa` and `--splits data/splits/split_manifest.json`.

Features: version `f1`, allowlist only, computed from `project_request(record)` fields (question, pre_text, table, post_text):
- **Question:** chars, words, count of numbers, count of 4-digit years, and keyword flags: percent/%, change/increase/decrease/growth, ratio, average/mean, total/sum, difference, portion/share, and the first word (what/how/is/did/other).
- **Table:** rows, columns, cells, fraction of numeric cells, count of numbers.
- **Text:** pre_text plus post_text chars and sentence count; prompt chars (`build_prompt` length, known before the call).
- **Never used:** id, filename, company, year-from-id, qa.* (answer, exe_ans, program, gold_inds), any response, usage, latency or grade field, and validation outcomes.

Outputs go to `build/04/<artifact_version>/`, which is git-ignored. Committed copies of the small, deterministic files go to `models/04/`:
- `features_train.csv`: task_id, group, features. Committed is the schema only, as `feature_schema.json` with names, types and a sha.
- `cv_predictions.jsonl`: per (task, model, learner): fold, raw p, calibrated p, label.
- `metrics.json`: per model and learner, the Brier score, log loss, ROC AUC and ECE (10 equal-width bins), with the constant base-rate baseline for reference. Also contains the ablation table (ΔBrier when the question, table or text group is dropped).
- `reliability.json` plus `reliability_<model>.svg`: bins with mean p, observed rate and n. The plot is a stdlib-written SVG, no matplotlib.
- `cost_curve.json`: on train out-of-fold predictions, cost and accuracy from the actual 03 traces for:
  - (a) each single model;
  - (b) "cheapest model with calibrated p ≥ τ, else Pro" for τ in 0.05 steps;
  - (c) the oracle cheapest-correct lower bound, labelled as using labels.

  It is descriptive only. No τ is chosen here.
- `manifest.json`: artifact version, seed 20261219, Python and package versions, feature-schema sha, split-manifest sha, outcomes sha, grader version, prompt version, learner settings, and the sha of each model file.
- `models/<model>_<learner>.joblib`: final fit on all train plus the calibrator. Git-ignored, and loaded only from paths this code wrote.
- `parity_fixture.json` (committed): 20 fixed train feature rows with expected calibrated p per model, to 1e-9.

Units: probabilities in [0, 1]; costs in USD as Decimal strings, from 03 `est_usd`.

## Design
- **Learners:** per model, `LogisticRegression` (L2, standardized inside a pipeline; C ∈ {0.1, 1, 10}) and `HistGradientBoostingClassifier` (max_depth ∈ {2, 3}, learning_rate 0.05, max_iter ∈ {100, 300}, min_samples_leaf 20). Both are scikit-learn.
- **Nested group CV on train only:**
  - Outer: 5-fold `GroupKFold` by company-year (`group_key`).
  - Inner: within each outer-train set, 4-fold group CV picks the hyperparameters and produces out-of-fold raw scores. A Platt (sigmoid) calibrator is fit on those scores.
  - Model: the chosen model is refit on the outer-train set and predicts the outer-test fold; the calibrator is then applied.
  - Result: every reported metric comes from groups unseen by both the model and the calibrator. All transforms (scaling) are fit inside folds.
- **Final artifact:** the same procedure on all of train. Inner CV picks hyperparameters and fits the calibrator, then the model is refit on all of train.
- **Choosing between learners:** done on outer-CV Brier only. A learner is "useful" if its Brier beats the base-rate baseline by more than 1 standard error across outer folds; otherwise the report says so.
- **Alternative considered:** isotonic calibration. It's more flexible but overfits with about 750 points per fold; Platt is chosen.
- **Determinism:** fixed seed; one thread for boosted trees (`OMP_NUM_THREADS=1` set by the CLI); sorted inputs. Reruns are byte-identical on the same platform and package versions.
- **CLI:** `python -m src.agentroute.train --outcomes … --data … --splits … --out build/04/<version>`. Dependencies: numpy, scipy, scikit-learn and joblib, pinned in requirements.txt. This is the first non-stdlib modelling dependency, and the suite still runs on stdlib unittest.

## Phase L: SageMaker reproduction and registration (separate approval)
- Run the same training as a SageMaker training job: scikit-learn framework container, `ml.m5.large`, under 10 minutes. Register the candidate in a model package group, `agentroute-04`.
- Show that the downloaded artifact passes `parity_fixture.json`.
- Needs: an S3 bucket (private, SSE), a SageMaker execution role, profile `research`, region us-east-2. The account has SCPs, so the preflight must confirm that these actions are allowed.
- Exposure: under $1 of compute plus cents of S3. Proposed ceiling $2.
- Cleanup: delete the bucket objects and model package after review, or keep them as evidence. Your choice.

## Risks, failure handling, cost ceiling and rollback
- **Small data** (946 tasks, 123 groups): wide fold variance. Report the mean ± SE across folds, never a single number.
- **Missing pieces stop the run:** a task missing a model's outcome, a task absent from the train split, or a sha mismatch → exit 1 before fitting. Validation or held-out IDs in `--outcomes` → refused.
- **Leakage guard:** features are built only from `project_request`, and a test changes the labels, program, id and filename and expects identical features.
- **Nova-only:** Micro is dominated by Lite on train, so the policy may reduce to Lite vs Pro. Claude outcomes, if access returns, need a new 03 run, and 04 is then rerun as a new artifact version.
- **Cost:** offline $0. Phase L at most $2, only after approval. No rollback needed offline (outputs are staged and swapped atomically via `outputs.write_dir`).

## Acceptance matrix
**Offline checks:**
| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 04-A | a record; a copy with altered qa.*, id, filename and extra keys | extract features | identical vectors; names == schema f1 allowlist | test_features::test_no_leakage | tests |
| 04-A | edge records (empty pre/post text, 1×1 table, non-numeric cells, no numbers in question) | extract | finite values, no exception | test_features::test_edge_cases | tests |
| 04-B | outcomes file | build dataset | one row per train task, 3 labels each; missing model, non-train ID, held-out or validation ID, or sha mismatch → exit 1 before fitting | test_train::test_dataset_guards | tests |
| 04-C | grouped data | outer and inner CV | no group appears in both fit and score sets at any level; scaler fit only on fit rows | test_train::test_group_isolation | tests |
| 04-D | hand-built p and y | metrics | Brier, log loss and ECE equal hand-computed values; base-rate baseline present | test_metrics | tests |
| 04-E | same inputs twice | train CLI | metrics.json, cv_predictions.jsonl and manifest.json byte-identical | test_train::test_deterministic | tests |
| 04-F | final artifact | reload and predict parity rows | max abs diff ≤ 1e-9; the manifest lists seed, versions, schema, split and outcome shas | test_train::test_parity_and_manifest | models/04/ |
| 04-G | real train outcomes | train CLI | metrics per model and learner with the baseline, ablations, reliability SVGs, a cost curve with τ grid and oracle; a usefulness verdict per model | `python -m src.agentroute.train …` | build/04/…, models/04/metrics.json |
| 04-H | regression | full suite | all earlier tests pass on 3.12 (and 3.11 if dependencies install) | unittest discover | PROGRESS.md |

**Live checks** (phase L, need approval; a mock cannot satisfy them):
| ID | Then | Evidence |
|---|---|---|
| 04-L1 | Preflight: S3, SageMaker and IAM actions allowed under the SCPs; dry run with exposure and cleanup | runs/04/preflight.json |
| 04-L2 | The SageMaker training job reproduces the artifact; parity ≤ 1e-6 against the fixture | runs/04/sagemaker.json |
| 04-L3 | Candidate registered in model package group `agentroute-04` (PendingManualApproval) | runs/04/sagemaker.json |

## Ordered tasks
1. Pin numpy, scipy, scikit-learn and joblib in requirements.txt and install them in .venv.
2. Tests 04-A to 04-F first (red), then `features.py`, `metrics.py` and `train.py`.
3. Full suite. Run 04-G on the real outcomes and write the report summary to PROGRESS.
4. Stop for review. Phase L only after a separate approval.

## Decisions (at most 3, one line each: question | options | recommendation)
1. Validation outcomes in 04 | unused (reserved for 05 policy selection) / used for calibration | **unused**: nested CV on train gives honest calibration, and validation stays clean for 05.
2. SageMaker | phase L of this milestone (separate approval, ≤ $2) / move to 07 | **phase L here**, as the roadmap asks, run only after the offline results are reviewed.
3. Training label | `correct` (grader primary) / `strict_correct` | **correct**, with strict reported alongside.

## Change log
- 2026-12-19: drafted.
- 2026-12-19: accepted with decisions 1-3 as recommended (validation unused in 04; SageMaker as phase L with separate approval; label = correct).
- 2026-12-19 (BUILD): scikit-learn 1.10 renames logistic C to alpha = 1/C; the code uses alpha when available (same model), C on older versions. Committed evidence in models/04/ (no model binaries); full outputs in build/04/04.1.
