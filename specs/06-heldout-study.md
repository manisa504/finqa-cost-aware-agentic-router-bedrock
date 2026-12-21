# 06 | Held-out study of the frozen policy | Accepted
User outcome and decision supported: a single, pre-registered test of whether the frozen 05 policy beats always using the premium model on unseen questions. The decision this supports is whether the router is worth deploying (07), or whether the project reports a negative result. The expected outcome, stated before any held-out data is touched, is a failed cost gate (see Power).

## Dependencies and evidence from previous phase
- Frozen policy: policies/05/policy.json, policy 05.1, learned(0.75), sha recorded in that file. Validator v1, features f1, artifact 04.2 (fit on train only).
- Held-out split (sealed since 01): 500 questions; 477 scored after grader exclusions; 123 company-year groups. No model has seen it, and no outcome has been read.
- 03 harness: Bedrock provider, budget reservation, journal and resume. 05 executor: Router, Ledger, Store.
- Validation facts (selection set, already used):
  - **Validation result:** the policy is 0.689 vs Pro 0.697; cost ratio 0.970; cost-per-success reduction 1.8%.
  - **Pro latency:** p50 568 ms, p95 986 ms (wall clock).
  - **Planning cost:** held-out matrix ≈ $0.57 expected, ≈ $4.9 worst case (reservations × 3 attempts); live policy run ≈ $0.50 expected, ≈ $4.4 worst case.

## Power (assessed before testing; recorded, not tuned on)
- **Method:** resample validation company-year groups to the held-out size (123 groups, 2,000 simulations). In each simulation, apply the gates, using an inner bootstrap for the accuracy bound.
- **Cost gate:** about 0.000 chance of passing (≥ 30% cost-per-success reduction). The policy sends almost every task to Pro.
- **Accuracy gate:** about 0.88 chance of passing (lower 95% bound above −2 pp).
- **Both gates:** about 0.000.
- **Conclusion:** the study is very likely to report a failed cost gate. It is still worth running once. It is the only unbiased estimate, it measures live latency and behaviour, and it costs about $1.10. Decision 1 records the choice.

## In scope / excluded
In scope:
- Unsealing held-out once, recorded in the journal.
- The three-model held-out matrix.
- Replay of the frozen policy on that matrix.
- A separately costed live execution of the frozen policy.
- Mechanical gate evaluation and a report.

Excluded:
- Any change to the policy, validator, features, prompts, models or thresholds after unsealing (no retuning).
- Claude (still blocked).
- SEC challenge data or any non-FinQA set. These would be a separate, later study, kept apart from FinQA results.
- AWS deployment (07).

## Inputs and outputs
- **Phase 1, matrix.** `bench --split heldout --unseal-heldout policies/05/policy.json`.
  - The flag is new. It refuses unless policy.json's sha256 matches its own content and the frozen versions (validator v1, features f1, artifact 04.2, prompt v1, grader 02.2) match the code.
  - The journal header records the policy sha and the time of unsealing.
  - Output: runs/06-heldout-matrix (attempts, tasks, run.json, journal; responses git-ignored).
  - Models: Micro, Lite and Pro, 477 × 3 = 1,431 first attempts (≤ 1,500), maxTokens 512, temperature 0, retries ≤ 2.
- **Phase 2, replay.** `python -m src.agentroute.study replay`: the frozen policy on the phase 1 traces. It uses the same `replay` code as 05 with the 04.2 predictor, and Pro alone as the baseline on identical inputs.
- **Phase 3, live policy.** `python -m src.agentroute.study live`:
  - Runs the Router with Bedrock providers on the 477 held-out requests, one at a time, request_id = task_id. The Ledger is set to the phase ceiling; the deadline is 30 s per task.
  - Records each call, wall latency end to end and cost, plus the grader outcome, which is computed after the Router returns and never fed back.
  - Output: runs/06-heldout-live (journal-backed Store; resume skips completed request_ids).
- **Analysis:** `python -m src.agentroute.study report` → runs/06/report.md and gates.json.

## Gates (pre-registered; evaluated mechanically, not interpreted after the fact)
- **Primary comparison:** the phase 2 replay vs Pro alone on the same held-out matrix (paired, identical responses).
- **G1, cost:** the policy's cost per success is at least 30% lower than Pro's (point estimate). A 95% paired company-year bootstrap CI is reported.
- **G2, accuracy:** the lower 95% bound of the accuracy difference (policy − Pro) is above −2.0 pp. Paired company-year bootstrap, 2,000 resamples, seed 20261219.
- **G3, latency:** the live policy's measured p95 end-to-end latency is at most 1.2 × the measured p95 wall latency of Pro's single calls in phase 1.
- **Pass:** all three gates pass. Otherwise "failed", listing which gates. If a phase stops early (budget or uncertain calls), the result is "inconclusive".
- **Accuracy rules:** every task counts. Failures, invalid answers, abstentions, budget and deadline stops, and uncertain calls are all incorrect.
- **Cost per success:** total cost divided by correct tasks, or "undefined" if none are correct.
- **Latency labelling:** replay latency is labelled "replayed"; phase 3 is "measured". The two are never mixed.
- **Secondary results** (descriptive only): live policy accuracy and cost vs replay (non-determinism); each single model; strict accuracy; low-confidence rate; escalation rate.

## Design
- **Alternative considered:** skip the held-out run and report the power analysis alone. It saves about $1, but leaves no unbiased evidence and no live latency, so the run goes ahead.
- **Order:**
  1. Commit this spec.
  2. Check that the policy sha is unchanged.
  3. Run phase 1, then 2, then 3.
  4. Report.

  Analysis code is written and tested on fixtures before held-out is unsealed.
- **Seal:** after unsealing, bench still refuses held-out for any other policy sha. Rerunning or resuming the same experiment is allowed; nothing tuned on held-out is allowed.

## Risks, failure handling, cost ceiling and rollback
- **Cost:** phase 1 ceiling $3 and phase 3 ceiling $2. Each is enforced by its own reservations, so the total is ≤ $5 against an expected ~$1.10. Approval names account …1790, us-east-2, the three Nova model IDs and these ceilings. A dry run is shown first.
- **Uncertain calls:** they stop the phase (bench refuses to resume until resolved; the Router does not escalate). The report labels a phase with uncertain calls as such.
- **Non-determinism:** live answers may differ from the matrix answers. Both are reported; the primary gates use the paired replay.
- **Rollback:** no AWS resources are created. A mistaken run can be discarded only by recording why; a held-out result is never silently re-run.
- **Billing:** reconciled separately, ≥ 24 h later.

## Acceptance matrix
**Offline checks:**
| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 06-A | bench on held-out | without the flag / with a policy whose sha or versions mismatch / with the frozen policy | refused / refused / allowed, with the policy sha in the journal header and run.json | test_study::test_unseal_guard | tests |
| 06-B | hand-built paired results | gate evaluation | G1 to G3 pass/fail exactly at the boundaries; cost per success undefined with zero correct; failures count as incorrect; a phase that stopped early → inconclusive | test_study::test_gates | tests |
| 06-C | fixture matrix plus a fake live provider | replay, live, report | the report has all gates, both latency labels and secondary results; live resume skips completed request_ids; grading happens after routing | test_study::test_pipeline | tests |
| 06-D | regression | full suite | all earlier tests pass on 3.12 (and 3.11) | unittest discover | PROGRESS.md |

**Live checks** (need approval; a mock cannot satisfy them):
| ID | Then | Evidence |
|---|---|---|
| 06-L1 | Dry run and approval; phase 1 complete within $3; 1,431 rows; journaled | runs/06-heldout-matrix/run.json |
| 06-L2 | Phase 3 complete within $2; 477 request results with measured latency | runs/06-heldout-live/ |
| 06-L3 | Gates evaluated mechanically; report states pass / fail / inconclusive with CIs | runs/06/report.md, gates.json |
| 06-L4 | Billing reconciled ≥ 24 h later, kept separate from estimates | PROGRESS.md |

## Ordered tasks
1. Tests 06-A to 06-C first (red). Then the bench unseal flag and `study.py` (replay, live and report subcommands).
2. Full suite, then commit before unsealing.
3. With approval: dry run, then phase 1, 2 and 3, then the report.
4. Stop for review.

## Decisions (at most 3, one line each: question | options | recommendation)
1. Run held-out although power says the cost gate will almost surely fail | run once (~$1.10) / skip and report power only | **run once**: it gives the only unbiased estimate and live latency for very little cost.
2. Ceilings | phase 1 $3 + phase 3 $2 (≤ $5 total) / one $5 pool | **$3 + $2**: each phase is bounded on its own.
3. Primary evidence for G1 and G2 | paired replay on the matrix / live policy run | **paired replay**: identical inputs and responses; the live run is secondary and is where G3 comes from.

## Change log
- 2026-12-20: drafted. Power analysis done on validation before any held-out access.
- 2026-12-20: accepted with decisions 1-3 as recommended (run once; ceilings $3 + $2; paired replay is primary for G1/G2).
- 2026-12-20 (framing, Manisha): the docs present the project as a portfolio build of a cost-aware agentic router. The gates are described as self-set stretch targets, and a descriptive hindsight savings ceiling (79%) is reported. Thresholds, verdict and evidence are unchanged; nothing was retuned.
