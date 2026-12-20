# 03 | Bedrock pilot and label collection | Accepted 2026-12-19, BUILD in progress
User outcome and decision supported: the first real model outcomes. Three Bedrock models answer the 47 scored pilot questions under a hard cost ceiling, logged per call with actual tokens and cost estimates. After Manisha reviews the pilot failures, a second approval expands the run to the development matrix (train + validation). These outcomes become the router's training labels in 04.

Dependencies and evidence: 02 done (grader 02.2, prompt v1, bench harness, fake provider; 62 tests). Splits and exclusions locked. Carried over from REVIEW 02 G4: write each call to disk as it completes, and resume without re-billing.

In scope: the Bedrock provider (Converse API), a price snapshot, budget reservation, dry run, a per-call journal with resume, the pilot run (phase A), the pilot failure report, and the development matrix (phase B, separate approval).
Excluded: held-out (sealed until 06), any AWS resource creation (no S3, IAM, Lambda), router training, prompt changes after seeing outcomes (a prompt change needs a new version and a re-run).

## Facts
- Local: AWS CLI 2.37.12; profiles `research`, `default`, `awsnew`, all region us-east-2. boto3 is not installed in .venv.
- Pilot: 50 questions, 3 excluded by the grader → 47 scored. Prompt v1 is ~4,500 characters median and 6,868 max; ~60,600 input tokens per model in total (chars/3.5, conservative).
- Development matrix: 1,428 scored train + validation questions, ~1.95 M input tokens per model.
- Per the Bedrock skill:
  - Model IDs and inference profiles change, so they must be looked up in the account (`list-foundation-models`, `list-inference-profiles`).
  - Anthropic models need a one-time use-case form.
  - `maxTokens` must always be set.
  - Retry only on Throttling, ModelTimeout, ServiceUnavailable and InternalServer errors.
  - Never hardcode prices.

## Design
**Provider.** `BedrockProvider` calls `bedrock-runtime` Converse.
- Settings: `maxTokens` 512, temperature 0, no system prompt, no extended thinking.
- The SDK's own retries are off (botocore `total_max_attempts=1`), so every attempt is visible to the harness and logged.
- Read timeout 60 s.
- Data recorded: `usage.inputTokens`/`outputTokens`, `metrics.latencyMs` (provider latency) and wall-clock latency, recorded separately.
- Error mapping:
  - Throttling → `throttled`.
  - ModelTimeout, ServiceUnavailable, InternalServer → `transient`. Retried with backoff of 2 s then 4 s, plus jitter.
  - Validation, AccessDenied, ResourceNotFound → not retried.
  - A read timeout or connection drop after sending → `uncertain`. Not retried, because it may have been billed.

**Price snapshot.** `data/pricing/bedrock_<region>_<date>.json` records:
- the source (the AWS Price List API, `aws pricing get-products --service-code AmazonBedrock`, read-only and free; or the pricing page, entered by hand)
- the retrieval date and region
- the exact model or profile IDs
- per-million input and output USD for each model

Manisha approves it before any call. A model missing from the snapshot → stop before any call.

**Budget reservation.**
- Before each call, reserve the worst case: input token estimate (prompt chars / 2.5) × input price + 512 × output price.
- A call happens only if actual spend so far + this reservation stays at or under the ceiling. Otherwise the run stops cleanly with status `budget_stop`.
- After the call, the reservation is replaced by the actual cost. If usage is missing, the reservation is kept as the charge.

**Journal and resume.**
- The output directory holds an append-only `journal.jsonl`, fsynced after each write.
- Before each call, an `intent` record (task, model, attempt, reservation) is written. After the call, the attempt row is written.
- On resume, completed (task, model) pairs are skipped.
- An `intent` with no completed row is an uncertain call. The run refuses to continue until it is resolved, either by `--mark-uncertain-as-error` or manually.
- `attempts.jsonl`, `tasks.jsonl` and `run.json` are rebuilt from the journal at the end.
- Response text goes to `responses.jsonl`, which is not in Git, for failure review.

**Dry run.** `--dry-run` makes no calls and prints:
- the profile, region and model IDs (the account alias and model availability come from the read-only preflight, runs/03/preflight.json; the dry run itself makes no AWS calls)
- the price snapshot
- the number of calls
- the maximum exposure per model and in total, against the ceiling

**Phases.**
- **A (pilot):** 47 tasks × 3 models = 141 first attempts; at most 423 with retries.
- **Gate:** a pilot report with outcomes per model, format compliance, latency, cost, and 10 invalid or wrong responses per model for Manisha to read. It also re-estimates the cost of phase B from the actual tokens.
- **B (development matrix):** 1,428 × 3 = 4,284 first attempts, reusing the compatible pilot rows. This needs a second, explicit approval with its own ceiling.

## Planning estimate (assumed list prices, not verified; to be replaced by the snapshot)
Assumed per million tokens:
- economy (Nova Micro class): ~$0.035 in / $0.14 out
- balanced (Haiku class): ~$1 in / $5 out
- premium (Sonnet class): ~$3 in / $15 out

| | Worst case: every call uses 512 output tokens and is retried twice | Expected: ~80 output tokens, no retries |
|---|---|---|
| Phase A pilot | ≈ $2.20 | ≈ $0.35 |
| Phase B matrix | ≈ $68 | ≈ $10 |

## Risks, failure handling, rollback
- Unknown pricing, a missing model or credentials, or an uncertain call → stop before the next call.
- There is no AWS state to roll back (no resources are created).
- Spend stays bounded by the reservation check. An AWS Budgets alert is recommended, but it is not a hard cap.
- Estimated cost is kept separate from billing. Cost Explorer reconciliation happens 24–48 h later and is recorded as a separate PROGRESS entry.
- Data sent to Bedrock is public FinQA report text only. No secrets, no labels, no IDs.

## Acceptance matrix
**Offline checks** (stub boto3 client; no network; part of the suite):
| ID | Given | When | Then | Test |
|---|---|---|---|---|
| 03-A | stub Converse responses | invoke | usage, latencyMs and stopReason mapped; maxTokens 512 and temperature 0 sent; SDK retries disabled | test_bedrock::test_request_and_mapping |
| 03-A | each Bedrock error class, read timeout | invoke | maps to throttled / transient / non-retryable / uncertain | test_bedrock::test_error_mapping |
| 03-B | snapshot missing a model; malformed snapshot | load | exit 1 before any call | test_pricing |
| 03-C | ceiling below the next reservation | run | stops with `budget_stop`; no call made past the ceiling; spent + reserved ≤ ceiling at every step | test_budget |
| 03-D | run killed mid-way | resume | completed pairs not re-called; dangling intent → refuses until resolved | test_journal |
| 03-E | dry run | run | zero calls; exposure ≤ ceiling printed | test_bench_live::test_dry_run |
| 03-F | held-out split, or fixture prices with the Bedrock provider | run | refused | test_bench_live::test_guards |

**Live checks** (need approval; a mock cannot satisfy them):
| ID | Then | Evidence |
|---|---|---|
| 03-L1 | Read-only checks: caller identity, account alias (or the reason it is unavailable), region, and model/profile IDs confirmed in the account (sts, iam list-account-aliases, list-inference-profiles, get-foundation-model-availability) | runs/03/preflight.json |
| 03-L2 | Phase A complete within the ceiling; 141 (task, model) rows; every harness call journaled | runs/03-pilot-nova/run.json (Claude attempt: runs/03-pilot) |
| 03-L3 | Pilot failure report reviewed by Manisha before phase B | runs/03-pilot-nova/report.md; review recorded in PROGRESS.md |
| 03-L4 | Estimated cost vs. Cost Explorer, recorded separately ≥ 24 h later | PROGRESS.md |

## Ordered tasks
1. Add boto3 to .venv, pinned in requirements.txt.
2. Write tests 03-A to 03-F, then providers_bedrock.py, pricing.py, the budget and journal in bench, and the CLI flags.
3. Full suite.
4. With approval: preflight (03-L1), then the price snapshot, then the dry run.
5. Phase A.
6. Write the report, then stop for review.

## Decisions (question | options | recommendation)
1. AWS profile and routing | which profile (`research`, `default`, `awsnew`), region us-east-2 with `us.` cross-region inference profiles (data stays in the US) | **your profile choice; us-east-2 with `us.` profiles**
2. Models | economy Amazon Nova Micro, balanced latest Claude Haiku, premium latest Claude Sonnet available in the account; exact IDs pinned at preflight | **yes**
3. Pilot cost ceiling | $5 / other | **$5** (worst case ≈ $2.20 at assumed prices). The phase B ceiling is set after the pilot, from actual tokens.

## Change log
- 2026-12-19: drafted.
- 2026-12-19: accepted. Decisions: profile `research`, region us-east-2 with `us.` inference profiles; models Nova Micro / latest Claude Haiku / latest Claude Sonnet (IDs pinned at preflight); phase A ceiling $5. Phase B needs separate approval.
- 2026-12-19 (accepted by Manisha, "Approve Nova pilot"): Claude Haiku 5.5 and Sonnet 5.5 return AccessDenied "not available for this account" despite the use-case form and accepted agreements. Temporary swap, Claude deferred: economy `us.amazon.nova-micro-v1:0`, balanced `us.amazon.nova-lite-v1:0`, premium `us.amazon.nova-pro-v1:0` (all first-party, no Marketplace agreement). Prices: data/pricing/bedrock_us-east-2_2026-12-19_v2.json. Fresh run dir runs/03-pilot-nova (all three models in one experiment). Dry run: max exposure $0.49, ceiling $5 unchanged. Limitation: one model family, so the quality spread may be narrower than with Claude.
- 2026-12-19: phase B approved (Nova Micro/Lite/Pro, train + validation, total ceiling $5) and run: runs/03-dev-train, runs/03-dev-validation. Correction (2026-12-19, BUILD 04): the pilot is a subset of train, so phase B re-ran the 47 pilot tasks inside runs/03-dev-train instead of reusing the pilot rows (about $0.05 of duplicate spend).
- 2026-12-19 (REVIEW 03 fixes): the alias comes from the preflight, where it is denied by an organization SCP; the dry run makes no AWS calls. Model access is checked with get-foundation-model-availability. Two manual 5-token Claude probes via the AWS CLI (both AccessDenied, zero tokens) ran outside the harness journal; 03-L2 covers harness calls. The committed pilot report omits gold answers and response text; the full version is git-ignored.
