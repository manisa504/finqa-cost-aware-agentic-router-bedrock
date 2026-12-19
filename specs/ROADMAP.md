# Delivery order
Draft each specification just before its build. Require evidence for each exit. First deliver the offline workflow, then generate labels, then evaluate a locked policy.

## 00 Offline preparation
Use 00-offline.md. Existing packaging tests only verify the input fixture.

## 01 Full data audit
Raw files landed and verified against upstream on 2026-12-19. Issues found on landing are listed in data/DATA_STATUS.md: company-year overlap across official splits, an unlabeled private_test, frequent answer/exe_ans disagreement. Inspect scripts/download_finqa.py before running. Verify actual release, counts, checksums, missing fields, duplicates, report overlaps and availability of test labels. Quarantine anomalies. If IDs repeat, retain source IDs with stable row keys and document the cause. Do not assume the downloader's counts or label requirements hold. Never substitute the preview. If test labels are unavailable, reserve labeled document groups before training. Save split manifest with seed, source revision and exclusions. Target 1,000 train / 500 validation / 500 held out, grouping by company and fiscal year across pages. Select 50 pilot questions from training only. Test zero group overlap.

## 02 Grader and offline benchmark
Freeze unit rules for decimals, percent, rounding, negatives, yes/no and abstentions. Test 93.5% versus 0.935 and wrong units. Independently review ambiguous labels. Record exclusion policy before scoring. Implement a fake provider, latency and per-million-token price fixtures. Emit one row per attempt plus task totals. Test retries, missing usage and malformed responses. No real charges.

## 03 Bedrock pilot and label collection
Verify region, versions, price snapshot and supported parameters. Dry-run 50 × 3 first attempts with explicit retry limits. Reserve a conservative upper bound before calls, stop on unknown pricing or unresolved charges. Capture task ID, prompt hash, model, attempt, tokens, latency, response, error, validator, correctness and estimated USD. Resume without rebilling completed calls. Inspect pilot failures before expansion. Collect development matrix only, up to 4,500 first attempts including compatible pilot rows. Seal test outcomes until 06.

## 04 Train and calibrate
Fit per-model logistic and boosted-tree success predictors using pre-call features. Group cross-validation by report, fit transforms inside folds. Use separate groups for calibration and policy selection. Compare reliability plots, Brier score and feature ablations. Estimate cost including escalation from development traces. Save seed, dependencies, feature schema, split hash and artifact version. Reproduce on SageMaker AI and register the candidate under approved scope. Verify prediction parity with local fixtures.

## 05 Routing and agent execution
Compare each single model, fixed rules, cheap-first cascade and learned policy. Choose minimum expected total cost among eligible models subject to validation-tuned quality, remaining funds and deadline. Validate evidence, unit, arithmetic and schema without labels. Allow only typed arithmetic/table tools, no eval. Bound retries and escalation, fail closed on uncertain reservations. Test cheap success, escalation, abstention, concurrent budget races and duplicate events. Freeze policy and evaluator versions.

## 06 Held-out study
Run all three models on identical held-out inputs (up to 1,500 first calls) plus separately costed live policy executions. Distinguish replay from measured latency. Include failures and abstentions in denominator of accuracy. Divide all costs by correct tasks, report undefined if none. Use paired report-cluster bootstrap intervals. Proposed gate: ≥30% cost per success reduction vs premium, lower 95% accuracy difference bound above −2 percentage points, P95 latency ≤1.2× baseline. Assess power before testing. Report inconclusive or failed gates honestly. No retuning. Separate later SEC challenge data from FinQA.

## 07 AWS staging and operations
Build SAM template for authenticated asynchronous API, Lambda, Step Functions Standard, DynamoDB conditional reservations, private S3 and CloudWatch. Validate locally. Deploy only to approved sandbox. Test submit/status, denied access, redacted logs, timeout, alarms, rollback and teardown. Record AWS evidence separately from local tests. Block promotion on failed gates.

## 08 Handoff
Build local Streamlit dashboard from measured logs. Show cost, quality, coverage, latency, calibration and failure slices. Provide model card, limitations, reproducible commands, rollback runbook and three-minute demo of success, escalation and abstention. Verify from fresh extraction. Document any unexecuted external evaluation or deployment.
