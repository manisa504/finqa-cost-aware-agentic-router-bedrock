# 05 | Routing policy, label-free validator and executor | Accepted
User outcome and decision supported: one frozen routing policy, chosen on validation, that answers each question at the lowest cost while staying close to Nova Pro's accuracy. It comes with an executor that enforces the budget, the deadline and idempotency. The decision this supports is which policy (if any) goes to the held-out study in 06. "No policy beats Pro alone at an acceptable quality loss" is a valid result.

## Dependencies and evidence from previous phase
- 03 traces (Nova Micro / Lite / Pro, grader 02.2, prompt v1):
  - Train, used for designing the policy families and checking the validator: runs/03-dev-train (946 × 3).
  - Validation, used only to select the policy: runs/03-dev-validation (482 × 3; 75 groups).
  - Response text is in the git-ignored responses.jsonl, present locally.
- 04 artifact 04.2: calibrated per-model P(correct) from f1 features (AUC 0.57–0.61). Fit on train only, so its predictions on validation are honest.
- Facts from train (descriptive, used only to shape the design):
  - **One-step arithmetic check.** Test: is the answer equal to a context number, or one +, −, ×, ÷ or % change of two context numbers? It accepts most answers. Micro: 558 of 669 wrong answers pass, while 17 of 277 correct answers fail. As an accept rule it is weak; a rejection is informative but rare.
  - **Cross-model agreement.** Lite agreeing with Pro → Lite correct 80.6% of the time (62% of tasks agree). Micro agreeing with Lite → 64.6% (36% agree).
  - **Example policy.** Call Micro and Lite, and call Pro only if they disagree: accuracy 0.652 at $0.719, vs Pro alone 0.666 at $0.930.
  - **04 cost curve.** τ = 0.65 routing: 0.669 at $0.828. Label-using oracle: 0.738 at $0.161.

## In scope / excluded
In scope:
- Validator v1 (label-free).
- Policy families and an offline replay of them on the 03 traces.
- Selection on validation under a quality constraint.
- A frozen policy file.
- An executor library with a budget ledger, deadline, idempotency and escalation, tested with fake providers.

Excluded:
- New model calls (replay uses the existing 03 responses).
- Held-out (sealed until 06).
- AWS deployment (07).
- Changing prompts. A prompt that asks for operands would need new paid runs; it is listed as future work.
- Claude (still blocked).

## Inputs and outputs
Inputs:
- runs/03-dev-{train,validation}/{tasks,attempts,responses}.jsonl and run.json. Provenance is checked: complete, grader 02.2, prompt v1.
- build/04/04.2 models and manifest. models/04/parity_fixture.json is checked before use.
- data/finqa and the split manifest (request text only, through `project_request`).

**Validator v1** (`validator.py`, no labels, no eval). It maps (request, response text) to:
- `schema`: ok / invalid / abstain (using the grader's JSON parse).
- `unit_cue`: the declared unit vs question cues (a percent or change question expects percent or ratio). Values: consistent / inconsistent / n.a.
- `support`: one-step typed arithmetic over the numbers parsed from the question, table and text. The operations are identity, +, −, ×, ÷, % change, and ×100 / ÷100 scaling, with half-unit tolerance. Values: supported / unsupported.
- `agree(a, b)`: whether two responses match within tolerance and scale.

Numbers are parsed with a regex into Decimal. Nothing is evaluated as code, and at most 80 numbers are used per context.

**Policy families**, replayed per task with actual 03 costs and responses. A policy sees only features, responses and validator output, never labels.
1. `single(m)` for each model.
2. `rule(keywords)`: Pro if the question has a percent/change cue, else Lite. Fixed before looking at validation.
3. `cascade(order, accept)`:
   - orders: Micro→Lite→Pro, Lite→Pro, Micro→Pro;
   - accept = schema ok and support (and unit_cue not inconsistent).
4. `agree(pair, fallback)`: call both models in the pair; if they agree, return the cheaper one's answer, else the fallback. Pairs: (Micro, Lite) and (Lite, Pro). Fallbacks: Pro, or Lite's answer.
5. `learned(τ)`: the cheapest model with calibrated p ≥ τ, else Pro. τ ∈ {0.30, 0.35, …, 0.80}.
6. `learned_cascade(τ)`: start as in `learned(τ)`, then escalate on validator rejection.

**Selection** on validation, done once:
- **Eligible:** accuracy ≥ Pro-alone accuracy − 1.0 pp (point estimate).
- **Choose:** the lowest cost per correct among the eligible. Ties → fewer calls, then a simpler family.
- **Also reported:** a paired company-year bootstrap (2,000 resamples, seed 20261219) of the accuracy difference and the cost ratio vs Pro.
- **If nothing is eligible:** the frozen policy is `single(Pro)`, and the result is reported as negative.

**Outputs:**
- `policies/05/policy.json`, frozen and committed. It holds:
  - the policy version 05.1 and family;
  - its parameters (order, τ, pair);
  - the validator version v1, feature version f1 and artifact 04.2;
  - the hashes of the validation run and split manifest;
  - the selection rule, plus the selected policy's validation accuracy, cost and CI;
  - the sha of the file itself.
- `policies/05/comparison.json` and `.md`: every candidate's validation accuracy, strict accuracy, cost, cost per correct, calls per task, escalation rate, and latency p50/p95. Latency is the replayed sum of 03 provider latencies, and the summary labels it as replayed.
- `policies/05/validator_train.json`: the validator's accept rates on correct vs wrong train responses (labels used here only to describe the validator, never inside it).

**Executor** (`route.py`): `Router(policy, providers, ledger, store, clock)`.
- `answer(request_id, request, funds_remaining, deadline_ms)`:
  - Idempotent: a repeated `request_id` returns the stored result and makes no calls.
  - Before each call, it reserves the worst-case cost (bench `reservation`) in the `Ledger`, and skips a model that doesn't fit the funds left or the time left (by 03 p95 latency for that model).
  - After the call, it settles to the actual cost, or keeps the reservation if usage is missing.
  - An `uncertain` outcome fails closed: no escalation, the reservation stays charged, and the result is `uncertain`.
  - Retries follow bench rules (throttled/transient, at most 2).
  - It returns answer, unit, models called, cost, status (answered / abstained / budget / deadline / uncertain) and a validator trace.
- `Ledger`: a thread-safe compare-and-reserve with a lock. Its interface is shaped for the DynamoDB conditional write in 07.
- `Store`: an idempotency map, in memory with an optional JSONL file.

## Design
- **Alternative considered:** a fully learned joint policy (a contextual bandit over model sets). It's more expressive, but with 482 validation tasks it would overfit, so simple families with one or two parameters are compared instead.
- **Replay vs live:** replay reuses each model's single 03 response, so an escalation never re-asks the same model. Live behaviour in 06 may differ, because temperature-0 outputs are not fully deterministic. 06 measures it.
- **Abstention:** the executor abstains only when the final response is invalid or itself abstains. An unsupported but valid answer is returned with a `low_confidence` flag, because abstaining scores as incorrect anyway (see Decision 3).
- **Freeze:** after selection, policy.json is committed, and 06 refuses a policy whose sha or versions don't match.

## Risks, failure handling, cost ceiling and rollback
- **Overfitting to validation:** the families are few, and τ is the only grid. The bootstrap CI is reported next to the point estimate, and the selection is done once and logged.
- **Weak signals:** the 04 AUCs are about 0.6 and the validator's specificity is low, so the gain over Pro may be small or negative. The result is reported as is.
- **Inputs:** missing responses for a task, a provenance mismatch, or a parity-fixture mismatch → exit 1 before any replay. Held-out IDs → refused.
- **Executor safety:** the ledger never lets reservations exceed the funds, including under concurrent requests; duplicates never call twice; uncertain calls never escalate.
- **Cost:** $0. No AWS calls. Rollback: none needed (files only).

## Acceptance matrix
**All offline:**
| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 05-A | crafted responses and contexts (valid, invalid JSON, abstain, a percent question with a ratio answer, an answer equal to a/b of table numbers, an answer from no operation, huge contexts) | validate | expected schema, unit_cue and support values; at most 80 numbers used; no eval | test_validator | tests |
| 05-A | the validator module and a policy decision | inspect and run | no label field is read (a sentinel label change leaves every decision unchanged) | test_validator::test_label_free | tests |
| 05-B | a hand-built 3-task trace | replay each family | calls, cost, chosen answer and escalations equal hand-computed values | test_replay | tests |
| 05-C | candidate table | select | the eligibility rule is applied; ties broken as specified; the Pro fallback is used when none is eligible; bootstrap deterministic with the seed | test_select | tests |
| 05-D | executor, fake providers | cheap success / escalation / abstention / invalid final / deadline skip / budget skip | expected status, calls and settled cost in each case | test_route | tests |
| 05-D | 20 concurrent requests sharing one ledger with funds for about 5 | answer | total reserved never exceeds the funds; settled spend ≤ funds; each request either answered or ended with budget status | test_route::test_concurrent_budget | tests |
| 05-D | the same request_id sent twice (also concurrently) | answer | one set of calls; both get the same result | test_route::test_duplicate_events | tests |
| 05-D | a provider returns `uncertain` | answer | no escalation; the reservation is kept; status uncertain | test_route::test_uncertain_fails_closed | tests |
| 05-E | real traces | `python -m src.agentroute.policy select …` | comparison over all families on validation; policy.json frozen with versions and shas; rerun byte-identical | CLI run | policies/05/ |
| 05-F | regression | full suite | all earlier tests pass on 3.12 (and 3.11) | unittest discover | PROGRESS.md |

## Ordered tasks
1. Tests 05-A to 05-D first (red).
2. `validator.py`, `replay.py`, `policy.py` (selection and CLI), `route.py`.
3. Full suite. Run 05-E on the real traces. Record the comparison in PROGRESS.
4. Stop for review. 06 uses only the frozen policy.json.

## Decisions (at most 3, one line each: question | options | recommendation)
1. Include the agreement families (two calls per task) | yes / no | **yes**: on train they are the strongest label-free signal.
2. Quality constraint for selection | Pro − 1 pp (point) / Pro − 2 pp / bootstrap lower bound ≥ −2 pp | **Pro − 1 pp point**, leaving headroom for the 06 gate (lower 95% bound above −2 pp).
3. Unsupported but valid final answer | return with low_confidence / abstain | **return**: abstaining scores as incorrect, and the flag stays visible.

## Change log
- 2026-12-20: drafted.
- 2026-12-20: accepted with decisions 1-3 as recommended.
- 2026-12-20 (BUILD): unit_cue fires on explicit percent wording only (percent, %, percentage); 'change' questions are often absolute amounts. The rule family keeps the wider percent/change cue. Funds live in the shared Ledger (no per-request funds argument). Fallback yes/no parsing accepts only a bare yes/no or one right after an answer cue ('no idea' is invalid). Selection CLI is src.agentroute.selection (renamed from select in REVIEW 05 fixes).
