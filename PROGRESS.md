# Progress

## Current status
- Milestone 00: **done** (reviewed, gaps G1, G3 and G4 fixed), 22 tests green.
- Data: full FinQA (train 6,251 / dev 883 / test 1,147 labeled; private_test 919 unlabeled) in data/finqa, verified against upstream.
- AWS: nothing running (07 stack torn down). Est. Bedrock spend about $2.66.
- Milestone 01: **done**. Splits in data/splits (train 1,000 / validation 500 / held-out 500 / pilot 50), capped at 20 per company-year.
- Milestone 02: **done** (reviewed, gaps fixed), 62 tests green, grader 02.2.
- Milestone 03: **done except 03-L4** (billing reconciliation on or after 2026-12-20). All-Nova swap; Claude blocked, deferred. REVIEW 03 gaps fixed. Est. Bedrock spend $1.67.
- Milestone 04: offline **done and reviewed**, gaps fixed, artifact 04.2. Predictors beat the base rate weakly (AUC 0.57-0.61). Phase L (SageMaker, ≤ $2) needs separate approval.
- Milestone 05: **done and reviewed**, gaps fixed. Frozen policy learned(0.75): −0.8 pp vs Pro at 0.970 cost (near-negative).
- 03-L4 / 06-L4 billing: usage reconciles to the token; billed cost $0.00 (estimated) so far; 06 usage not posted yet. Daily recheck scheduled (session-only).
- Claude: still AccessDenied ("not available for this account"). AWS case 179780868900005 (Account and billing, Marketplace) opened 2026-12-20; likely Marketplace payment method (check the org payer account).
- Milestone 06: **done and reviewed**, gaps fixed. Held-out verdict **FAILED** (G1 cost −2.1% vs −30% needed; G2 pass; G3 p95 3,044 vs 840 ms). Est. spend $0.98. Seal pinned in policies/heldout_seal.json.
- Milestone 07: **done and reviewed**, gaps fixed; torn down. Staging stack passed smoke, security, ops and rollback; prod promotion blocked by 06. Billing check 07-L8 on or after 2026-12-21.
- Milestone 08: **done and reviewed**, gaps G1-G6 fixed: dashboard (Streamlit and static summary), demo, model card, reproduce, runbook; fresh-copy check PASS at ea38456. $0.
- Repo: public at github.com/manisa504/finqa-cost-aware-agentic-router-bedrock (main).
- Next prompt: `Billing recheck` on or after 2026-12-21

## Log
## 2026-12-19 | Step 0 cleanup + SPEC 00 review | Done, BUILD 00 pending
Cleanup: deleted IMG_3618.zip (byte-identical to AgentRoute_Claude_Code.zip), Manisha_AgentRoute_AWS_Starter_Package.zip (strict subset, files verified identical with cmp) and the root blueprint .docx (identical to docs/ copy). Flattened AgentRoute_AWS/ into the root. Original package kept intact at _archive/AgentRoute_Claude_Code.zip. FinQA-main.zip (upstream commit 0f16e28, full splits) moved untouched to data/raw/ for milestone 01. Both git-ignored.
Environment: default python3 is 3.10.13 (violates 3.11+). Created .venv with uv on Python 3.12.13, stdlib only. Local git repo initialized, no remote.
Baseline (.venv/bin/python): scripts/inspect_data.py → exit 0, preview only, 8 records, median 14.5 question words, median 24 table cells. unittest discover → 1 test, OK.
Preview SHA-256: 5ce57466dbae380f61532480cc85873619b26ccb3cd5368c7059c190bbc45abe
Spec 00: clarifications 1–10 and acceptance matrix added, status Accepted. Acceptance IDs 00-A..00-E all unimplemented.
Blockers: none. No network, AWS or paid calls made.
Next prompt: I accept spec 00. BUILD 00 only. Run the tests, demonstrate the outputs, update PROGRESS.md and stop.

## 2026-12-19 | BUILD 00 | Done, REVIEW 00 pending
Acceptance IDs 00-A, 00-B, 00-C, 00-D, 00-E: all mapped tests pass. Tests were written first and failed (no module) before implementation.
Files: src/agentroute/{__init__,schema,review,prepare}.py; tests/{_support,test_prepare,test_review,test_prepare_cli,test_docs}.py; docs/00-offline.md; .gitignore adds build/.
Commands and observed results (.venv/bin/python 3.12.13):
- python -m unittest discover -s tests -v → 18 tests, OK (also OK on Python 3.11.5).
- python -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview → exit 0; requests.jsonl 8 lines, labels.jsonl 8 lines.
- summary.json: record_count 8, unique_ids 8, source_kind preview, answer_exe_mismatch [ETR/2011/page_341.pdf-3], unit_review 5 [C/2017/page_328.pdf-1, DVN/2007/page_58.pdf-2, ETR/2004/page_213.pdf-2, JPM/2008/page_85.pdf-3, PNC/2013/page_207.pdf-1], non_numeric_review 0.
- Second run to build/preview2 → cmp identical for all 3 files. SHA-256: requests 20e0358b…, labels 32f57bc5…, summary d14834c4….
- Duplicate-JSON-key input against existing build/preview → exit 1, one stderr line, previous output byte-identical, no staging dir left.
- Source SHA-256 unchanged: 5ce57466dbae380f61532480cc85873619b26ccb3cd5368c7059c190bbc45abe.
Additions beyond the matrix (all tested): rejects NaN/Infinity, invalid UTF-8, control characters in id and empty/non-list tables; refuses to replace an --out directory holding unexpected files; diagnostics never echo source text (ID truncated to 80 chars, control chars replaced).
Assumptions: unique_ids is a count; record indices in diagnostics are 0-based; source_kind is fixed to "preview" until 01.
Blockers: none. No network, AWS or paid calls. Changes not yet committed.
Next prompt: REVIEW 00. Check each acceptance ID against actual files and test results. Report gaps without edits.

## 2026-12-19 | Data landing + instruction cleanup | Done
Data: extracted dataset/*.json from data/raw/FinQA-main.zip (commit 0f16e28, unzip -t OK) into data/finqa. Ran scripts/download_finqa.py into a scratch dir: train/dev/test SHA-256 identical to the extracted files, 8,281 records, 0 cross-split ID overlap. Wrote data/finqa/manifest.json (versioned). The milestone 00 validator passes all 8,281 labeled records. private_test fails on missing labels, as expected.
Landing findings for 01, in data/DATA_STATUS.md: company-year overlap across official splits (train/test 243); private_test unlabeled, with 726 IDs shared with test; answer/exe_ans mismatches under the strict tolerance (train 934, about 63% explained by rounding); about 55% of answers are percentages.
Instructions: rewrote CLAUDE.md (same rules, shorter; replies now end with at most 3 one-line decisions instead of an interview question; BUILD commits locally when green, never pushes), START_HERE.md (prompt table), README.md (current status), specs/TEMPLATE.md (decisions section). Added a landing note to ROADMAP 01.
Commits: milestone 00 and this entry committed locally. No push.
Next prompt: REVIEW 00.

## 2026-12-19 | REVIEW 00 + gap fixes | Done
Review: 00-A to 00-E all met on a fresh clone (byte-identical outputs, hashes as recorded; 18 tests on 3.12 and 3.11). The real dev split (883 records) projects to exact allowlist requests.
Gaps fixed (tests first; 4 of 5 new checks failed before the fix): G1 Unicode line breaks in an ID could split a diagnostic line, so IDs must now be printable and display_id replaces every non-printable character; G3 IDs with leading or trailing whitespace are rejected; G4 tests added for swap rollback (the code was already correct) and the 20-line cap. G2 (source_kind fixed to "preview") is deferred to SPEC 01.
Results: 22 tests OK on 3.12.13 and 3.11.5; train/dev/test still pass validation with 0 errors; preview output hashes unchanged (requests 20e0358b, labels 32f57bc5, summary d14834c4).

## 2026-12-19 | BUILD 01 | Done, REVIEW 01 pending
Accepted with decisions 1A (held-out from official test only), 2 quarantine Q2, 3 commit data/splits.
Tests first: 16 new tests (test_audit, test_splits, test_audit_cli, source-kind). All failed before implementation. 4 of them use the real data and skip if data/finqa is absent.
Files: src/agentroute/audit.py (new), outputs.py (staged swap moved out of prepare.py, shared), schema.record_errors made public, review.rounding_explains, prepare --source-kind {preview,finqa} (G2).
Results: 38 tests OK on 3.12.13 and 3.11.5. `audit --data data/finqa --out data/splits --seed 20261219` → exit 0; train 1000, validation 500, heldout 500, pilot 50. Rerun and a 3.11 run are byte-identical.
Audit: 799 company-year groups, 8,281 labeled. Quarantine 598 records (Q1 74, Q2 456, Q3 73, Q4 0). Exclusions: private_test 919, train/dev in held-out groups 1,283, unused test 568, unused development 3,832. Overlap and duplicate counts match the spec's facts.
Assumption: unused questions in chosen groups are left out, never moved to another split.
Next prompt: REVIEW 01.

## 2026-12-19 | REVIEW 01 + gap fixes | Done
Review: a fresh clone reproduces data/splits byte for byte, and the suite passes. Probes: a list-valued id/filename crashed the audit with a traceback (G1, medium); a non-object train record was misreported as an unlabeled file (G2, low); the real-data test did not assert private_test unlabeled (G3, low). All fixed test-first (3 new checks failed before the fix). 40 tests OK on 3.12 and 3.11; locked splits unchanged.
Design concern raised as a decision for 02: train concentration (largest company-year contributes 71 of 1,000; top 5 groups 26%). Held-out is spread across 125 groups, max 18.

## 2026-12-19 | BUILD 02 | Done, REVIEW 02 pending
Decisions: 1 cap 20 per company-year (splits re-locked, rules 01.2); 2 the model declares a unit, both scales accepted only as a fallback, strict accuracy and format compliance reported; 3 half-unit tolerance.
Files: src/agentroute/{grader,exclusions,prompt,providers,bench}.py; audit.py cap; fixtures/{prices_fixture,fake_script_demo}.json; data/grading/grader_exclusions.json; docs/02-grader.md.
Tests: 18 new (test_grader, test_exclusions, test_prompt, test_bench, cap). The exclusions, prompt and bench tests failed before implementation. The grader tests were written before the code but not run red first. 58 tests OK on 3.12.13 and 3.11.5.
Results: splits re-locked at 1,000/500/500/50; largest train group 71 → 20. Grader exclusions: train 54, validation 18, held-out 23. Demo bench on the pilot (fake provider, always abstains, FIXTURE prices): 47 tasks run (3 excluded) × 2 models = 94 calls; deterministic (cmp identical); held-out refused with exit 1.
Bug found by the demo and fixed test-first: the prescribed abstain JSON was counted as non-compliant.
Correction: earlier notes called PNC "3044%" a likely lost decimal point. It is consistent (36197/1189 = 30.44 as a ratio = 3,044%), and the grader treats it as valid.
Next prompt: REVIEW 02.

## 2026-12-19 | REVIEW 02 + gap fixes | Done
Review: a fresh clone reproduces the splits, exclusions and demo bench byte for byte; 02-A to 02-F met. Probes found: G1 plain-text fallback took trailing numbers ("rounded to 1 decimal place" → 1); G2 JSON followed by braces was treated as broken; G3 different fake scripts shared an experiment ID; G4 a provider exception lost all earlier rows.
Fixes, test-first (6 new checks, all failed before the fix): grader 02.2 answer-phrase fallback and a first-valid-JSON scan; the experiment ID includes provider config and exclusions hashes; provider exceptions are logged as an unretried `exception` error. Limitation kept and documented: with no "answer" phrase, the fallback still takes the last number. Exclusions regenerated (only grader_version changed). 62 tests OK on 3.12 and 3.11.
Carried to SPEC 03: write each call to disk as it completes, and resume without re-billing (G4 full).

## 2026-12-19 | SPEC 03 | Drafted
Read the amazon-bedrock skill references (model selection, Converse SDK). Local check only, no AWS calls: AWS CLI 2.37.12, profiles research/default/awsnew (us-east-2), boto3 not installed. Pilot = 47 scored tasks, ~60.6k input tokens per model. Planning estimate at assumed (unverified) list prices: pilot worst case ~$2.20, expected ~$0.35. Phase B (dev matrix) needs separate approval.

## 2026-12-19 | BUILD 03 (offline part) | Done; live part blocked
Files: src/agentroute/{providers_bedrock,pricing}.py (new); bench.py rewritten (plan_run dry run, fsynced journal with intent before each call, per-call worst-case reservation against the ceiling, budget_stop, resume without re-billing, uncertain calls refuse until --mark-uncertain-as-error, backoff with jitter, live guards); providers.py adds wall_latency_ms; requirements.txt (boto3 1.45.5); .gitignore adds runs/**/responses.jsonl.
Tests: test_bedrock (stub client: request mapping, SDK retries off, error mapping), test_live_bench (pricing provenance, budget stop, missing usage charged at reservation, resume/no re-bill, experiment mismatch, backoff, dry run, guards, CLI dry run makes no calls). 78 tests OK on 3.12.13 and 3.11.5. The offline demo bench is unchanged and deterministic (cmp identical).
Fix during build: a model with zero completed tasks under budget_stop crashed the summary (int total); _usd now coerces to Decimal.
03-L1 preflight: blocked. `aws sts get-caller-identity` (profile research, us-east-2) → "Your session has expired. Please reauthenticate using 'aws login'." No other AWS calls succeeded; nothing was billed.
Remaining: preflight (03-L1), price snapshot, dry run, then explicit approval before phase A (03-L2/L3). Phase B and billing reconciliation (03-L4) come later.

## 2026-12-19 | BUILD 03 preflight (03-L1) + dry run | Done; awaiting phase A approval
Remote `aws login --profile research` succeeded. Read-only calls only: sts identity (AccountFullAccessRole, account …1790); iam list-account-aliases denied by an org SCP (no alias exists to show); list-inference-profiles: us.amazon.nova-micro-v1:0, us.anthropic.claude-haiku-5-5, us.anthropic.claude-sonnet-5-5 ACTIVE; get-foundation-model-availability: Nova Micro fully available; all Anthropic models AUTHORIZED but agreement NOT_AVAILABLE. Saved to runs/03/preflight.json.
Prices (AWS Price List API, us-east-2, standard regional tier, per 1M in/out): Nova Micro 0.035/0.14; Haiku 5.5 0.11/0.55; Sonnet 5.5 2.20/11.00. Snapshot: data/pricing/bedrock_us-east-2_2026-12-19.json (sha 031596ef…).
Dry run (pilot, 47 tasks × 3 models, maxTokens 512, 2 retries): 141 first attempts, up to 423 calls; first-attempt exposure $0.48; max exposure $1.44 vs ceiling $5. No run dir created, no model calls.
Access: CLI use-case submission rejected ("Invalid form data", likely empty website); Manisha submitted the form in the console. Agreement offers for haiku-5-5 and sonnet-5-5 accepted (pay-as-you-go Marketplace subscriptions, no upfront fee); status AVAILABLE at 14:25 PST. Still no model calls.

## 2026-12-19 | BUILD 03 phase A (03-L2) | Partial: Nova only, Claude blocked
Approved scope: account …1790, us-east-2, us.amazon.nova-micro-v1:0 + us.anthropic.claude-haiku-5-5 + us.anthropic.claude-sonnet-5-5, ceiling $5.
First attempt failed before any call: boto3 needs botocore[crt] for `aws login` credentials. Installed awscrt 0.38.0, pinned in requirements.txt.
Run: runs/03-pilot (experiment c22a54f129e5b5ea), status complete, 141 calls, est. spend $0.00198. Nova Micro: 22 correct / 24 wrong / 1 abstain of 47. Haiku 5.5 and Sonnet 5.5: 47/47 access_denied each (not retried, zero tokens).
One manual 5-token Converse to Haiku 5.5 reproduced: AccessDeniedException "anthropic.claude-haiku-5-5 is not available for this account", although the agreement shows AVAILABLE and the use-case form is on file.
Claude rows in runs/03-pilot are final; a Claude retry needs a new run dir (e.g. runs/03-pilot-claude).
Retry at 14:44 PST (~20 min after agreements became AVAILABLE): 5-token Converse to haiku-5-5 and sonnet-5-5 still AccessDeniedException "not available for this account". No Claude pilot run. Not billed.

## 2026-12-19 | BUILD 03 phase A, all-Nova swap (03-L2) | Done; 03-L3 review pending
Manisha approved the swap (spec 03 change log): us.amazon.nova-micro-v1:0 / nova-lite-v1:0 / nova-pro-v1:0, ceiling $5, prices v2 snapshot.
Run runs/03-pilot-nova (experiment b2bd4f915490fdeb): complete, 141 calls, 0 errors, 0 retries, all end_turn, est. $0.0508.
Accuracy (of 47): Micro 21 (0.447), Lite 27 (0.574), Pro 34 (0.723). Format compliance 0.979 / 1.0 / 1.0. Cost per correct $0.000094 / $0.000126 / $0.001335. Latency p50 377 / 390 / 431 ms.
Headroom: some model correct on 38/47; only Pro correct on 8. Micro gave 22 correct in runs/03-pilot vs 21 here at temperature 0 (noise of 1-2 tasks).
Phase B re-estimate from actual tokens (1,428 tasks x 3 Nova models): expected $1.54, worst case $13.99.
Report: runs/03-pilot-nova/report.md (outcomes, latency, cost, 10 wrong/invalid per model). responses.jsonl kept local (git-ignored).
Open: 03-L3 review, phase B approval, 03-L4 billing reconciliation on or after 2026-12-20, Claude access.

## 2026-12-19 | BUILD 03 phase B (development matrix) | Done
Approved: Nova Micro/Lite/Pro, train + validation, total ceiling $5 (train run ceiling $5, validation ceiling $5 minus train spend = $3.96).
runs/03-dev-train (experiment 75bfb7cf2e90b48e): complete, 946 tasks x 3, 2,838 calls, est. $1.0404. runs/03-dev-validation (aff933c09fc9cfd1): complete, 482 x 3, 1,446 calls, est. $0.5799. Total est. $1.62. 0 errors, 0 retries, 1 max_tokens stop.
Train accuracy: Micro 277/946 (0.293), Lite 542 (0.573), Pro 630 (0.666); some model correct 698. Validation: Micro 146/482 (0.303), Lite 254 (0.527), Pro 336 (0.697); some model correct 356.
Cost per correct (train): Micro $0.000147, Lite $0.000129, Pro $0.00148. Lite is cheaper per correct than Micro on the dev matrix.
Pilot vs dev: Micro 0.447 on the 47-question pilot vs ~0.30 on dev, so the pilot overstated Micro; small samples mislead.
Bedrock est. spend for the day: about $1.67 (pilot runs $0.053 + phase B $1.62). Estimates only; reconcile with billing on or after 2026-12-20.

## 2026-12-19 | REVIEW 03 | Done; gaps G1-G5 open
Checks: full suite 78 OK; 03 tests via discover OK (running `tests.test_live_bench` by module name fails only on the `_support` import path). Journals: intents = attempts = tasks in all three runs (141 / 2,838 / 1,446), so no uncertain calls. responses.jsonl not tracked in Git. Prompts carry no IDs or labels.
Met: 03-A, 03-B, 03-C, 03-D, 03-E (dry run prints counts and exposure), 03-F, 03-L2 (via the swap run runs/03-pilot-nova).
Gaps:
- G1 (medium) 03-L3: no explicit record that Manisha reviewed the pilot report before phase B; the approval message did not mention it.
- G2 (medium) spec drift: the swap entry still says "proposed"; evidence paths name runs/03-pilot (the Claude-blocked run), not runs/03-pilot-nova and runs/03-dev-*.
- G3 (low) 03-L1 partial: account alias is denied by an SCP (recorded); availability was checked with get-foundation-model-availability instead of list-foundation-models. The dry run does not print the alias as the design says.
- G4 (low) two manual 5-token Claude probes via the AWS CLI were outside the journal (both denied, zero tokens).
- G5 (low) report.md commits gold answers and response excerpts for up to 30 pilot items; public FinQA, but raw-data policy says keep raw text out of Git.
Pending by design: 03-L4 billing reconciliation on or after 2026-12-20.

## 2026-12-19 | REVIEW 03 gap fixes | Done
G1: Manisha confirmed she reviewed the pilot report (runs/03-pilot-nova/report.md) before phase B; 03-L3 met.
G2: spec 03 swap marked accepted; evidence paths point to runs/03-pilot-nova and runs/03-dev-*; phase B approval logged.
G3: spec now takes the alias from the preflight (SCP-denied, recorded) and names get-foundation-model-availability; the dry run stays AWS-free.
G4: the two manual Claude probes are disclosed in the spec; 03-L2 covers harness calls.
G5: committed report.md drops gold answers and response text; full version in git-ignored report_local.md. The earlier commit e47c598 still holds the old version in history (not rewritten).
Suite: 78 OK.

## 2026-12-19 | SPEC 04 | Drafted
Inspected: 03 train outcomes 946 tasks × 3 (123 company-year groups, max 20, median 6); validation 482 × 3 (75 groups). Train base rates Micro 0.293 / Lite 0.573 / Pro 0.666. Outcome patterns: all wrong 248, all right 236, Lite+Pro 246, Pro only 120, Lite only 55. scikit-learn not in .venv (anaconda 3.11 has 1.4.2).
Spec: allowlisted pre-call features (f1), per-model logistic and boosted trees, nested 5×4 group CV with Platt calibration on train only, Brier/log loss/AUC/ECE vs base rate, ablations, reliability SVGs, descriptive cost curve, manifest and parity fixture. Phase L SageMaker under separate approval.

## 2026-12-19 | BUILD 04 (offline) | Done; REVIEW 04 pending
Decisions 1-3 as recommended. Dependencies pinned: numpy 2.5.5, scipy 1.18.1, scikit-learn 1.10.0, joblib 1.6.0, threadpoolctl 3.8.0, narwhals 2.31.0.
Files: src/agentroute/{features,metrics,train}.py; tests/{test_features,test_metrics,test_train}.py (all failed on import before the code). One test failure during build fixed in code (table_rows counted the header row out; spec says rows).
Suite: 91 tests OK on 3.12.13 and on 3.11.5 (anaconda, scikit-learn 1.4.2).
Run: `python -m src.agentroute.train --outcomes runs/03-dev-train/tasks.jsonl --out build/04/04.1` → 946 tasks, 123 groups, ~55 s; rerun byte-identical (metrics, cv predictions, manifest, cost curve, parity).
Out-of-fold, calibrated (selected learner) vs base-rate Brier: Micro boosted 0.1999 vs 0.2072 (AUC 0.615); Lite boosted 0.2353 vs 0.2455 (AUC 0.612); Pro logistic 0.2182 vs 0.2237 (AUC 0.566). All pass the usefulness rule (gain > 1 SE), but gains are small. ECE 0.02-0.04. Ablation: question features carry most of the signal.
Cost curve (train OOF, descriptive, no τ chosen): Pro alone 0.666 accuracy, $0.930; Lite alone 0.573, $0.070; τ=0.65 gives 0.669 at $0.828 (11% cheaper than Pro). Label-using bounds: cheapest-correct oracle 0.738 at $0.161; perfect-validator cascade 0.738 at $0.457.
Committed: models/04/ (metrics, manifest, schema, parity fixture, reliability, cost curve, SVGs). Model binaries git-ignored.
Correction: spec 03 said the pilot was a separate split; it is a subset of train, so phase B re-ran the 47 pilot tasks (~$0.05 duplicate).

## 2026-12-20 | REVIEW 04 | Done; gaps G1-G4 open
Checks: suite 91 OK; working tree clean before review. Real run already shown byte-identical on rerun. Features never read id or filename (source check); company-year is used only as the CV group.
Met: 04-A, 04-B, 04-C, 04-D, 04-E, 04-F, 04-G, 04-H.
Probes and gaps:
- G1 (medium) provenance: train does not check the outcomes' run.json (status complete, split train, grader 02.2, prompt v1). manifest.json states grader/prompt versions from code constants, so outcomes from another grader or prompt would be mislabelled.
- G2 (low) a missing strict_correct silently counts as 0 (affects strict_rate only).
- G3 (low) the learner is picked on the same outer folds used for the usefulness verdict (best of 2). Verdict holds for both learners on Micro and Lite; for Pro only logistic is clearly useful (boosted 0.2224 vs base 0.2237). Report both learners' verdicts.
- G4 (low) "ID in no split" is refused correctly (probe) but untested.

## 2026-12-20 | REVIEW 04 gap fixes | Done
Test-first (7 new checks failed before the fix; G4 passed already and now has a test).
G1: train requires run.json beside the outcomes with status complete, split train, grader 02.2, prompt v1; the manifest records outcomes_run (experiment 75bfb7cf2e90b48e).
G2: strict_correct must be boolean. G3: every learner gets its own usefulness verdict; the selected one is labelled as best-of-2. G4: an ID in no split is tested.
Artifact bumped to 04.2 (models/04 refreshed). Scores unchanged; cost curve byte-identical to 04.1. Verdicts: all six learner/model pairs pass, but Pro boosted only barely (gain 0.0013, SE 0.0010).
Suite 91 OK on 3.12 and 3.11.

## 2026-12-20 | SPEC 05 | Drafted
Probes on train (descriptive, used only for design): a one-step arithmetic support check accepts most answers (Micro 558/669 wrong pass; 17/277 correct fail), so its rejection is informative but rare. Agreement: Lite=Pro on 62% of tasks, Lite then correct 80.6%; Micro=Lite on 36%, 64.6%. Micro+Lite, Pro on disagreement: 0.652 at $0.719 vs Pro 0.666 at $0.930.
Spec: validator v1 (schema, unit cue, one-step typed arithmetic, agreement), six policy families replayed on 03 traces, selection on validation (eligible if accuracy ≥ Pro − 1 pp; min cost per correct; bootstrap CI reported), frozen policies/05/policy.json, executor with ledger, deadline, idempotency and fail-closed uncertain calls. No paid calls.

## 2026-12-20 | BUILD 05 | Done; REVIEW 05 pending
Decisions 1-3 as recommended. Files: src/agentroute/{validator,policy,replay,select,route}.py; tests/{test_validator,test_replay,test_select,test_route}.py (all failed on import first).
Fixed during build: yes/no fallback read 'no idea' as 'no' (caught by test_abstention); one validator test value was reachable by a valid operation and was replaced.
Suite: 112 tests OK on 3.12 and 3.11.
Run: `python -m src.agentroute.select --artifact build/04/04.2 --out build/05/a` (~40 s, rerun byte-identical) → policies/05/{policy,comparison,validator_train}.json, comparison.md.
Validation (482 tasks, 75 groups): Pro alone 0.697 at $0.518. Chosen learned(0.75): 0.689 (Δ −0.008, 95% CI −0.018 to −0.002), cost ratio 0.970 (0.952-0.986). Eligible: 5 of 32, all Pro-heavy. Cheaper families lose 3.5-40 pp (learned(0.65): −3.5 pp at 0.786 cost; Micro+Lite agreement: −9.3 pp at 0.711; Lite alone −17.2 pp at 0.075).
Validator v1 on train accepts 94-98% of correct and 85-87% of wrong responses: weak, as the spec predicted.
Train-to-validation drift: τ=0.65 looked Pro-level on train OOF (0.669 vs 0.666) but is −3.5 pp on validation; Pro itself is 0.697 on validation vs 0.666 on train.
Reading: with Nova-only models and pre-call features (AUC ~0.6), routing cannot cut cost much without losing accuracy. The 06 gate (≥30% cheaper, lower CI > −2 pp) will very likely fail with this policy. A negative result is valid.

## 2026-12-20 | REVIEW 05 | Done; gaps G1-G4 open
Checks: suite 112 OK, tree clean. Policy decisions are label-free (replay passes response text and pre-call p only; label-flip test). Held-out refused. Selection reran byte-identical. Only validation outcomes were used to choose τ/family.
Met: 05-A, 05-B, 05-C, 05-D, 05-E, 05-F.
Probes and gaps:
- G1 (medium) the executor retries throttled/transient calls back-to-back with no backoff; spec says "retries follow bench rules", which include 2 s / 4 s + jitter. Live throttling would be retried instantly.
- G2 (low) an internal exception (e.g. a missing p95 entry) is stored as a permanent `error` result for that request_id, so a client retry never re-executes. Only terminal outcomes should be stored; a crash should release the claim.
- G3 (low) select-time guards are untested: artifact hash mismatch, parity mismatch, run provenance mismatch, missing stored response.
- G4 (nit) the module name `select` matches a standard-library module; harmless with package imports, but `selection` would be clearer.
Result reading unchanged: the frozen policy saves ~3% at −0.8 pp; a near-negative result.

## 2026-12-20 | REVIEW 05 gap fixes | Done
Test-first: 3 new route checks failed before the fix; the 4 selection-guard checks passed already (guards existed, now covered).
G1: Router waits 2 s / 4 s + up to 0.5 s jitter between retries, and skips with `deadline` if the wait plus p95 would pass the deadline.
G2: a crash releases the request_id claim (Store.release) and re-raises; only terminal outcomes are stored, and a waiting twin re-claims.
G3: tests for a tampered artifact, a parity mismatch, a run-provenance mismatch and a missing stored response.
G4: src/agentroute/select.py renamed to selection.py (CLI `python -m src.agentroute.selection`).
Frozen policies/05 regenerated byte-identical. Suite 119 OK on 3.12 and 3.11.

## 2026-12-20 | 03-L4 billing reconciliation (first pass) + Claude check | Usage matched; cost pending
Approved by Manisha. One Cost Explorer query (~$0.01): get-cost-and-usage 2026-12-19..21, daily, by SERVICE and USAGE_TYPE.
Usage (Dec 19, AWS-marked estimated) equals our logged tokens exactly: Micro 1,822,724 in / 24,471 out; Lite 1,769,000 / 24,620; Pro 1,769,000 / 24,545. At the snapshot list prices that is $0.0672 + $0.1121 + $1.4937 = $1.6730, equal to our estimate.
Billed UnblendedCost is $0.00 for every service on the account (including S3, Glue and CloudWatch usage not from this project), so charges are either not yet rated or covered at the account/organization level. Billing is unresolved, not a match: recheck on or after 2026-12-21. Estimated and billed amounts are kept separate.
Claude: get-foundation-model-availability shows AVAILABLE/AUTHORIZED for haiku-5-5 and sonnet-5-5, but a 5-token Converse to each still returns AccessDeniedException "not available for this account" (zero tokens, not billed). Likely an account- or organization-level restriction; needs the AWS admin or a support case.

## 2026-12-20 | SPEC 06 | Drafted
Held-out: 477 scored (of 500), 123 groups; still sealed, no outcomes read.
Planning (no calls): matrix ≈ $0.57 expected / ≈ $4.9 worst; live policy ≈ $0.50 / ≈ $4.4. Pro wall latency on validation p50 568 / p95 986 ms.
Power (validation groups resampled to 123, 2,000 sims): P(cost gate ≥30%) ≈ 0.000; P(accuracy lower bound > −2 pp) ≈ 0.88; P(both) ≈ 0.000. The frozen policy saves 1.8% cost per success on validation.
Spec: unseal flag tied to the frozen policy sha; phase 1 matrix (1,431 calls), phase 2 paired replay (primary G1/G2), phase 3 live policy (G3 measured latency); gates pre-registered and evaluated mechanically.

## 2026-12-20 | BUILD 06 (offline part) | Done; held-out still sealed
Files: policy.load_frozen (sha and version check); bench --unseal-heldout (refuses without the frozen policy, records its sha and unsealed_at in the journal and run.json); replay.load_traces loads held-out only for the unsealing policy; src/agentroute/study.py (replay, live, report, evaluate_gates); Store.get/results.
Tests: tests/test_study.py (unseal guard, gate boundaries, undefined and inconclusive, full fake pipeline with resume and a dangling-intent refusal); all failed on import first. test_bench's sealed message updated (still refused). Suite 124 OK on 3.12 and 3.11.

## 2026-12-20 | BUILD 06 live study | Done; verdict FAILED (G1, G3)
Approved scope: account …1790, us-east-2, profile research, Nova Micro/Lite/Pro (us. profiles), ceilings $3 matrix + $2 live. Held-out unsealed with policies/05/policy.json (sha f8ee9cbf5676).
- Phase 1 matrix: `bench --split heldout --unseal-heldout ... --ceiling-usd 3` complete, 477 x 3 = 1431 calls, 0 retries, est. $0.5230.
- Phase 2 replay: `study replay` policy 0.67086 at $0.4561; Pro 0.67296 at $0.4674.
- Phase 3 live: `study live --ceiling-usd 2` complete, 477 requests, est. $0.4562; 466 answered, 11 abstained; 463 went to Pro, 14 to Lite.
- Report (runs/06/report.md, gates.json):
  - G1 FAIL: cost per success 2.1% lower (CI 0.9% to 3.5%), needs 30%.
  - G2 PASS: Δ −0.21 pp (CI −0.65 to 0.0).
  - G3 FAIL: live p95 3044 ms vs Pro matrix p95 840 ms.
- G3 note: the live latencies are bimodal (93 of 477 above 2 s, single call each, about 2 s over the rest), which fits one throttle backoff. Not verifiable: the live logs do not record attempts. Pre-registered verdict stands; no rerun.
- Reading: learned(0.75) routes almost everything to Pro, so it is close to Pro on cost and quality. A negative result.
- Total est. spend for 06: $0.979. Billing reconciliation pending (on or after 2026-12-21, with 03-L4).
Next: "REVIEW 06".

## 2026-12-20 | REVIEW 06 | Read-only; 4 gaps, none changes the verdict
Checks: `unittest discover -s tests` 124 OK on 3.12 and 3.11; test_study 5 OK; runs/06*/run.json, the journal header and report.md inspected.
Met:
- 06-A, 06-B, 06-C, 06-D.
- 06-L1: matrix 1431 calls, $0.523 ≤ $3; journal header has policy sha f8ee9cbf and unsealed_at.
- 06-L2: 477 live results, measured latency, $0.456 ≤ $2.
- 06-L3: gates.json and report.md, verdict failed (G1, G3), CIs shown.
Blocked: 06-L4 billing reconciliation (on or after 2026-12-21).
Gaps:
- G1 (Medium): the seal is not pinned. The spec says that after unsealing, bench refuses held-out for any other policy sha. In code, any self-consistent policy.json with matching versions can unseal into a new run dir. Untested.
- G2 (Medium): live does not record each call's attempts, latency or cost (spec: "records each call, wall latency end to end and cost"). Only the model list and totals are kept, so the G3 failure (93 of 477 at about 3 s) cannot be diagnosed.
- G3 (Low): the unseal check covers the policy sha and the policy/validator/feature versions, but not artifact 04.2, prompt v1, grader 02.2 or the split manifest at bench time. Mitigated: study checks the artifact manifest sha, and run.json records prompt v1 and grader 02.2.
- G4 (Low): the live dir is runs/06-live; the spec and the study docstring say runs/06-heldout-live.
Next: "Fix REVIEW 06 gaps" (code only; no held-out rerun).

## 2026-12-20 | Fix REVIEW 06 gaps G1-G4 | Done; no paid calls, no held-out rerun
- G1: the seal is now pinned. bench writes policies/heldout_seal.json (committed) on the first unseal, before any call, and refuses any other policy sha (real run and dry run). A dry run never writes the seal. study replay and live also require the seal. The seal was written from the 06 journal header: f8ee9cbf, experiment 05d26d700032f0fb, 2026-12-20T14:18:46-0800.
- G2: study live now logs every attempt to attempts.jsonl through a recorder that wraps the provider (model, attempt, error type, wall and provider latency, tokens, est. cost). The report adds a "live attempts" summary. The 06 live run predates this; the report says so. No rerun.
- G3: load_frozen also checks the artifact version (04.2) and pins prompt v1 and grader 02.2. bench refuses a policy selected on a different split manifest.
- G4: runs/06-live renamed to runs/06-heldout-live, as the spec says.
- Tests (red first): test_study::test_seal_pins_one_policy, ::test_unseal_checks_pipeline_versions; test_pipeline extended (attempt log, seal refusal for replay and live). `unittest discover -s tests` 126 OK on 3.12 and 3.11.
- Report regenerated: gates.json identical apart from the new live_attempts (null); verdict still failed (G1, G3).
Next: billing reconciliation for 03 and 06 on or after 2026-12-21 (06-L4).

## 2026-12-20 | Billing recheck 03 + 06 (03-L4 / 06-L4) | Pending: AWS has not billed yet
One Cost Explorer query (≈ $0.01), Dec 19-20, by usage type:
- 2026-12-19 (03): usage still equals the logged tokens. Micro 1,822,724 in / 24,471 out; Lite 1,769,000 / 24,620; Pro 1,769,000 / 24,545. UnblendedCost $0.00, marked Estimated.
- 2026-12-20 (06): no Nova usage posted yet (Cost Explorer lag).
Estimates (kept separate): 03 $1.6730 at list price; 06 $0.9792.
A daily recheck is scheduled (session-only cron, 09:17 local) until 06 usage posts and the cost is non-zero or final.

## 2026-12-20 | SPEC 07 | Drafted; awaiting decisions
specs/07-aws-staging.md: SAM (JSON template), IAM-auth HTTP API, Submit/Status/Route Lambdas (arm64 zip), Step Functions Standard, DynamoDB ledger and store, private S3, CloudWatch alarms. Staging only: promotion is blocked because 06 failed.
Acceptance: 07-A to 07-G offline; 07-L1 to 07-L8 live (deploy, smoke, security, timeout and alarms, rollback, teardown, billing).
Ceiling $2; teardown the same day. Local facts: SAM CLI and cfn-lint missing (to install into .tools/); Docker not running (not needed for the zip).
No AWS calls made.

## 2026-12-20 | BUILD 07 (offline part) | Done; awaiting live approval
Spec 07 accepted (IAM SigV4; zip package; frozen policy, staging only). Build clarifications are in the spec change log.
Code:
- infra/template.json (SAM, JSON).
- src/agentroute/aws_store.py: DynamoLedger and DynamoStore, conditional writes.
- src/agentroute/aws_handlers.py: submit, status, route; redacted JSON logs, EMF budget metric, parity mode.
- src/agentroute/deploy.py: promotion gate, package, plan, deploy, teardown; also removes the SAM deploy bucket if 07 created it.
- src/agentroute/aws_checks.py: preflight, smoke, security, ops, rollback.
- docs/07-aws.md: runbook.
Requirements: requirements-lambda.txt added; cloudpickle 3.1.3 pinned (it was installed but unpinned).
Tests: test_aws_store, test_aws_handlers, test_deploy, test_aws_checks, using offline stand-ins for DynamoDB/S3/Step Functions (logic only; live checks are the evidence). 155 OK on 3.12 and 3.11.
Commands and results:
- `sam validate --lint`: valid (SAM CLI 1.175.0, cfn-lint 1.58.0, in .tools/).
- `deploy package`: build/07/route.zip, 213,842,617 bytes unzipped (limit 262,144,000). Library test folders left out. Wheels: manylinux_2_28 aarch64, because numpy 2.5.5 has no manylinux2014 aarch64 wheel.
- `deploy plan --stage staging`: OK, 15 resources. `--stage prod`: refused (06 verdict failed).
- `aws_checks preflight` (read-only): account …1790, AccountFullAccessRole, the 3 Nova profiles ACTIVE, no agentroute or SAM-managed stack yet.
Not yet verified: the arm64 package on Linux (Docker not running); 07-L3 parity covers it.
Met offline: 07-A to 07-G. Live 07-L1 is half done (preflight); 07-L2 to L8 need approval.

## 2026-12-20 | BUILD 07 live (07-L1 to L7) | Done; stack torn down
Approved: account …1790, us-east-2, Nova Micro/Lite/Pro, $2 ceiling (Bedrock ledger $0.50). Evidence is in runs/07-aws/ (account masked).
- L1: preflight OK (read-only), plus the dry run above.
- L2: `deploy deploy --stage staging`: CREATE_COMPLETE. IAM roles were allowed. Stack outputs are in stack.json.
- L3: `aws_checks smoke --n 10` (validation only): 10/10 terminal, 7 correct (graded locally after return), est. $0.0112. Deployed vs local predictor max |Δp| = 0.0; policy sha f8ee9cbf.
- L4: `aws_checks security`: unsigned POST and GET → 403; all 4 public-access blocks on; Logs Insights found 0 matches for question text. A control query found 30 events, so the logs were searched.
- L5: `aws_checks ops`: 200 ms deadline → `deadline`; injected fault → `failed`; the ExecutionsFailed and RouteErrors alarms reached ALARM; injection set back to off (stack update).
- L6: `aws_checks rollback`: RouteMemoryMb=20000 update failed → UPDATE_ROLLBACK_COMPLETE; the next request was answered.
- L7: `deploy teardown`: stack and SAM-managed deploy stack deleted; tag query empty. Direct checks found no stacks, log groups, tables, buckets, functions, state machines, alarms or APIs left.
Est. Bedrock spend about $0.013 (smoke $0.0112 plus one post-rollback request); the deadline and fault requests made no model calls. Infrastructure (a few hours) is estimated at a few cents. Billing is separate (07-L8, on or after 2026-12-21).
Claude: 5-token retests still AccessDenied (not billed). The Support API needs a paid plan, so Manisha opened console case 179780868900005 (Marketplace). Leading cause: Marketplace payment method (check the org payer account).
Next: REVIEW 07.

## 2026-12-20 | REVIEW 07 | Read-only; 5 gaps (1 Medium, 4 Low), none changes a live result
Checks: `unittest discover -s tests` 155 OK; `sam validate --lint` valid; evidence pass flags true for smoke, security, ops and rollback. Read-only `iam list-roles` finds no agentroute roles left. Pins in requirements-lambda.txt equal requirements.txt (awscrt left out on purpose).
Met: 07-A, 07-B, 07-C, 07-D, 07-E, 07-F, 07-G, 07-L1 to 07-L7. Blocked: 07-L8 billing (on or after 2026-12-21).
Gaps:
- G1 (Medium): ops.json records `fault_injection_after: 'off'` as a constant, not read from the stack (the stack read is unused). The fact holds (the ops log shows the FaultInjection=off update succeeded), but evidence must be measured.
- G2 (Low): no test keeps requirements-lambda.txt pinned to requirements.txt (07-F says "match requirements.txt"); they match today only by hand.
- G3 (Low): teardown's direct resource checks (and the IAM role check) were run by hand, not in `deploy teardown`. A rerun would only do the tag query.
- G4 (Low): spec wording. 07-E says "prints the change set plan", but a change set needs AWS calls; plan lists the template's resources. 07-L1 mentions `sam build`, but a prebuilt zip is deployed.
- G5 (Nit): handler tests print JSON log lines into the test output.
Next: "Fix REVIEW 07 gaps" (code and spec wording only; no redeploy needed).

## 2026-12-20 | Fix REVIEW 07 gaps G1-G5 | Done; code, evidence notes and spec wording only (no redeploy)
- G1: ops now reads FaultInjection back from the stack and requires 'off' to pass. The existing ops.json carries a note: its value was written as a constant; support is the ops log (FaultInjection=off update succeeded) and the rollback deploy with off. Not re-measured, because the stack is gone.
- G3, plus a related constant found during the fix (teardown's `stack_deleted: True`): deploy.leftovers() measures stacks, tagged resources, IAM roles, log groups, tables, buckets, functions, state machines, alarms and APIs. Teardown passes only when all are empty. Re-measured live (read-only): all empty. teardown.json updated, and the constant removed.
- G2: test_deploy::test_lambda_pins_match_requirements.
- G4: spec 07-E and 07-L1 wording matches the build.
- G5: handler tests capture their own log output.
Suite: 157 OK on 3.12 and 3.11.

## 2026-12-20 | SPEC 08 | Drafted; awaiting decisions
specs/08-handoff.md: a stdlib data layer over committed runs; a thin Streamlit app (6 pages); a demo of success, abstention and escalation (from recorded traces, no calls); model card, reproduce, runbook, limitations and README; and a fresh-copy check.
Acceptance: 08-A to 08-I. All offline, $0.
Facts used:
- Streamlit not installed.
- Raw FinQA and joblib models git-ignored (4 real-data tests skip without the raw files).
- The frozen policy never escalated on held-out.

## 2026-12-20 | BUILD 08 | Done; awaiting review
Spec 08 accepted (Streamlit plus static summary; labelled cascade replay for escalation; fresh check skips the real-data tests).
Code:
- src/agentroute/dashboard_data.py: committed runs only; every section labelled with source and kind; missing → "not available"; schema mismatch raises.
- app/dashboard.py: 6 pages.
- src/agentroute/demo.py: success AES/2002/page_128.pdf-1 (Lite, live); abstention AMT/2007/page_29.pdf-3 (Pro, a range answer); escalation AAPL/2018/page_23.pdf-3 (the micro>lite>pro cascade replayed on validation, labelled not the frozen policy).
- scripts/fresh_check.sh.
Docs: README rewritten (the old one said "no results"); docs/MODEL_CARD.md (with limitations and not-executed), docs/REPRODUCE.md, docs/RUNBOOK.md.
Requirements: requirements-dashboard.txt (streamlit 1.68.0 + 27 more; no existing pin changed).
Tests: test_dashboard_data, test_demo, test_dashboard_app (AppTest, 6 pages), test_handoff_docs (doc numbers recomputed from run files).
Results:
- 173 OK on 3.12. 3.11: OK, skipped 1 (no streamlit there).
- `dashboard_data --out runs/08` is deterministic.
- `scripts/fresh_check.sh` at 21a7edc: PASS. Python 3.12.13, 173 OK, 5 skipped (4 real-data, 1 local-text demo), app smoke ran, dashboard.json byte-identical to committed, demo ran. Output in runs/08/fresh_check.txt.
Slip: while checking REPRODUCE commands I ran `scripts/download_finqa.py --help`. The script takes no flags, so it re-downloaded public FinQA into data/finqa and rewrote data/finqa/manifest.json. All 4 raw files verified byte-identical to the committed sha256; the committed manifest was restored with git checkout. REPRODUCE now warns that the downloader takes no flags.
Note: held-out single-model accuracy differs slightly between the matrix (grader only; Lite 0.541) and the replay (schema-failed answers abstain; Lite 0.539). The model card states both definitions.

## 2026-12-20 | REVIEW 08 | Read-only; 6 gaps (2 Medium, 4 Low); no wrong number found
Checks:
- 173 OK on 3.12 (3.11: 1 skip, streamlit absent).
- runs/08/fresh_check.txt committed: PASS at 21a7edc.
- Numbers in docs that no test covers were checked by hand and match the run files: train accuracies 0.293/0.573/0.666; held-out cost per correct $0.000148/$0.000136/$0.001456; 93 of 477 live requests over 2 s; 23 held-out exclusions; validation −0.8 pp (CI −1.75 to −0.19); Lite replayed 0.539; spend $1.62 / $0.98 / $2.66.
Met: 08-A, 08-B, 08-E, 08-F, 08-H, 08-I. Partly met: 08-C, 08-D, 08-G.
Gaps:
- G1 (Medium): numbers typed into prose, against the spec rule "recomputed from run files, never typed in": app overview "about 2%"; app latency "about 2 s above the rest"; demo context "2.1% cheaper", "the gate needed 30%". Correct today, but they would not follow the data.
- G2 (Medium, 08-D): slices the spec promised are missing: evidence type and question length (spec change log: "shown when data/finqa is present"), answer type, and validator rejections (spec Inputs). Only outcome, declared unit, company-year and coverage exist.
- G3 (Low): the spec's task-row schema (latency_label, has_table_answer, unit) differs from the code (declared_unit; latency labelled per section).
- G4 (Low, 08-A): not every table has its own source caption (the latency page's matrix table; the not-executed table).
- G5 (Low, 08-C): a corrupt JSON line raises JSONDecodeError (app crash), not DataError or "not available"; only rows with missing fields are tested.
- G6 (Low, 08-G): the doc test covers the headline numbers only; the hand-checked numbers above have no test.
Next: "Fix REVIEW 08 gaps".

## 2026-12-20 — Fix REVIEW 08 gaps G1-G6
Status: done. $0, no AWS or model calls.
- G1: headline prose (app, demo, summary.html) is computed by `dashboard_data.headline` from the data and the study.py gate constants. A test scans app/dashboard.py, demo.py and dashboard_data.py for typed numbers; only the "95% CI/bound" interval label is allowed. The live slow-group gap is now measured at 2.4 s (median to median); it was previously typed as "about 2 s".
- G2: `raw_records` + `slices(..., records=)` add evidence type, answer type and question length when data/finqa is present; `live_slices` adds status by validator flag. dashboard.json stays raw-free (`raw_slices` note) so the fresh clone is reproducible.
- G3: the spec 08 task-row wording now matches the code; change log updated. G4: source captions added under the latency matrix and the not-executed table. G5: a corrupt JSONL line raises DataError naming the file and line. G6: test_secondary_numbers (already added).
- Commands: `.venv/bin/python -m unittest discover -s tests` gives 179 OK; the 3.11 run gives 179 OK (1 skip, no streamlit). `bash scripts/fresh_check.sh` gives PASS at ea38456 (179 tests, 6 skips listed, dashboard.json byte-identical).
- Artifacts: runs/08/{dashboard.json, summary.html, fresh_check.txt}.
- Blockers: billing 03/06/07 on or after 2026-12-21; Claude access (case 179780868900005).
Next: "REVIEW 08" (re-check) or "Billing recheck" on or after 2026-12-21.

## 2026-12-20 — REVIEW 08 re-check + model card latency fix
Status: done. $0. Re-check: G1-G6 met. One new Low finding was fixed: MODEL_CARD said the slow group sits "about 2 s" above the rest, while the measured median-to-median gap is 2.4 s. test_secondary_numbers now checks it (red, then green). Suite: 179 OK (3.12), 179 OK with 1 skip (3.11).
Decision recorded: 04 Phase L (SageMaker) not run. It is a paid AWS change without approval, and it cannot change the FAILED held-out verdict. It stays listed under "not executed".
Next: "Billing recheck" on or after 2026-12-21 (03/06/07).

## 2026-12-20 — Repo name chosen
Decision (Manisha): the GitHub repo name will be `finqa-cost-aware-agentic-router-bedrock`. No remote yet, nothing pushed. Commit author: Manisha Shah. The email is still a laptop placeholder; it can be switched to her GitHub noreply address before the first push.

## 2026-12-20 — README and model card reframed (showcase)
Status: done. $0. Decision (Manisha): present the project as a portfolio build of a cost-aware agentic router. The README now leads with the system and its results; the gates appear as "self-set stretch targets" with the original numbers and met/not met. New computed figure: `dashboard_data.savings_ceiling` (hindsight upper bound, descriptive only). On held-out, a cheaper model was correct on 276 of 360 solvable questions, a ceiling of 79% vs 2.1% realised. Doc and headline tests check it. Future work: Claude/Fable tiers, stronger pre-call features, validator-driven escalation. Spec 06/08 change-log notes added; thresholds and verdict unchanged. Stale Current status lines fixed.

## 2026-12-20 — Public docs present measurements and findings
Status: done. $0. Decision (Manisha): no pass/fail or "negative result" framing in the public-facing docs. README, model card, runbook, dashboard and summary.html now report the held-out measurements with CIs (cost per correct 2.1% lower than Pro, accuracy −0.21 pp, live p95 3,044 vs 840 ms). The key finding is that difficulty prediction is the lever (79% hindsight ceiling). No number changed. The underlying records (runs/06/gates.json, runs/06/report.md, specs, this log) keep the original pre-registered verdict unedited. Tests: 180 OK (3.12), OK with 1 skip (3.11).

## 2026-12-20 — AWS architecture diagrams
Status: done. $0, no AWS calls. Seven draw.io diagrams use the official AWS Architecture Icons (mxgraph.aws4; each icon was checked in a rendered test sheet): system overview, serverless request path, routing decision, budget ledger and idempotency, security and observability, deploy/verify/teardown, data collection and billing. Generator: docs/architecture/generate_diagrams.py. Render: scripts/render_diagrams.sh (draw.io CLI; PNGs embed the diagram). Every resource matches infra/template.json. The README has a new Architecture section, and test_architecture_diagrams checks that each referenced PNG and .drawio exists.

## 2026-12-20 — README rewrite, charts, explainer video, project site
Status: done. $0, no AWS calls. README rewritten with the clarity skill (rewrite mode; every number kept). Six SVG charts are computed from committed runs (docs/charts/make_charts.py; palette and mark specs from the dataviz skill). A 62.7 s narrated explainer video was built from committed results (docs/video/make_video.py: macOS say, Chrome, ffmpeg). The "brag" skill is not installed, so the video was built directly. A GitHub Pages site (docs/index.html, built by docs/site/build_site.py; served from main /docs). New tests: test_charts_match_data, test_price_ratio, test_site_matches_data. Suite: OK on 3.12 and 3.11 (1 skip).

## 2026-12-20 — Site redesign (GitHub Pages)
- Status: done. docs/site/build_site.py rewritten: dark theme, self-hosted Geist fonts (OFL, docs/assets), animated hero (decorative; lane weights = measured cheapest-correct counts 138/138/84), stats grid, video player, 8-step interactive walkthrough, results table with accuracy bars, tabbed chart and architecture galleries, engineering-practices panel. All numbers still computed via dashboard_data.
- Higgs API: not available on this machine (no key, tool or connector), so no generated imagery was used.
- Checked: desktop 1440 px and phone 390 px screenshots; `.venv/bin/python -m unittest discover -s tests` → 184 OK; Python 3.11 → OK (skipped=1); scripts/fresh_check.sh → RESULT: PASS.
- Next prompt: Billing recheck (on or after Dec 21).

## 2026-12-20 — README redesign
- Status: done. README restructured to the amplication-style layout: centered light/dark logo (docs/assets/logo-*.svg), tagline, shield badges, site hero screenshot, Introduction, collapsible Highlights grid (docs/media/readme/*.png, captured from the project site), charts in 2-up grids, collapsible architecture diagrams, Usage, Development steps with notes, Resources. Content and numbers unchanged.
- Checked: `.venv/bin/python -m unittest discover -s tests` → 184 OK; all local README links resolve.
- Next prompt: Billing recheck (on or after Dec 21).

## 2026-12-21 — Explainer narration on ElevenLabs
Status: done. ElevenLabs text-to-speech (pay-as-you-go account, approved by Manisha; about 2,000 characters across two runs, one stopped). No AWS calls.
- docs/video/make_video.py: narration uses ElevenLabs (voice Matilda, eleven_multilingual_v2) when ELEVENLABS_API_KEY is set, else macOS `say`. The key lives in the macOS Keychain and is exported from ~/.zshrc; it is not in the repo.
- Video regenerated: docs/media/agentroute-explainer.mp4, 74.4 s (was 62.7 s). Slides and numbers unchanged.
- README, site (docs/site/build_site.py → docs/index.html) updated from "one minute" to "74 seconds".
- Checks: `.venv/bin/python -m unittest discover -s tests` → OK (184).
- Next prompt: Billing recheck.
