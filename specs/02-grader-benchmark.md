# 02 | Grader and offline benchmark | Draft
User outcome and decision supported: a frozen, tested grader and an offline benchmark harness. A fake model provider produces per-attempt rows and per-task totals, including cost from price fixtures. Milestone 03 then only swaps in Bedrock. Grading rules are locked before any real model output exists.

Dependencies and evidence: 00 (allowlist requests, `REQUEST_PROMPT_FIELDS`) and 01 (locked splits in data/splits, quarantine list). 40 tests green.

In scope: answer parsing, gold normalisation, grading rules, label exclusion policy, prompt template v1, a provider interface with a fake provider, price and latency fixtures, the attempt/task log schema, retries, and the benchmark CLI.
Excluded: any real model call or AWS step, routing (04/05), tuning anything on held-out outcomes.

## Facts (train + validation only, 1,500 questions; held-out labels not inspected)
- Percent answers: 894 (60%). Their exe_ans is a fraction (0.935 for "93.5%") in 778 cases, already a percentage number in 27, and inconsistent with the answer string at its own precision in 89.
- Plain-number answers: 537, of which 55 are negative. Decimal places: 0 dp 280, 1 dp 166, 2 dp 83, 3 dp 8.
- Other: 69. Of these, 35 are yes/no, and the rest include "$ 1.01", ".4", "2458.3 million" and stray text such as "[22] : we di…".

## Inputs and outputs
`.venv/bin/python -m src.agentroute.bench --split pilot --provider fake --script <fixture> --prices fixtures/prices_fixture.json --out build/bench-fake`
| Output | Contents |
|---|---|
| attempts.jsonl | One row per model call: experiment_id, task_id, model_id, attempt, prompt_version, prompt_sha256, input_tokens, output_tokens, latency_ms, stop_reason, error_type, response_sha256, parsed_answer, outcome, correct, est_usd |
| tasks.jsonl | One row per (task, model): attempts, total input/output tokens, total latency, total est_usd (null if any usage is missing), final outcome, correct |
| grader_exclusions.json | IDs excluded from scoring as ambiguous labels, with reasons. Computed by rule from labels only, before any model output. |
| run.json | Experiment ID, split, model IDs, prompt and grader versions, price fixture hash, retry policy, counts |

## Design
**Gold value.** The gold value is `exe_ans`, the executed program result, because answer strings are rounded. It counts as percent when the answer string ends in `%`. For percent golds, the scale (fraction or percentage number) is whichever is closer to the answer string's number. If neither scale agrees with the answer string within 1% relative, the label is ambiguous: excluded from scoring and listed.

**Prediction parsing.** The model is asked for JSON `{"answer": "..."}`. If that fails, the last number in the text is used. `$`, commas and spaces are stripped; `(5.2)` and `-5.2` are both negative; a trailing `%` is noted. Magnitude words (million, billion) are ignored, and the number is compared as written, in the table's units.

**Correct if:**
- Numeric: the parsed value is within tolerance of the gold value (decision 3). Percent scale follows decision 2. The sign must match.
- Yes/no: case-insensitive match.
- An empty, abstained or unparseable answer is incorrect, with outcome `abstain` or `invalid`. Both stay in the denominator.

**Exclusion policy.** Records quarantined in 01, plus `grader_exclusions.json`, are written before scoring and never changed after any model run.

**Provider interface.** `invoke(model_id, prompt) -> Response(text, input_tokens, output_tokens, latency_ms, stop_reason, error_type)`. The fake provider is scripted per (task, model, attempt) from a fixture file and never touches the network.

**Retries.** At most 2 retries, only on `throttled` or `transient` errors. Malformed responses are graded, not retried. Every attempt is logged and costed.

**Cost.** `Decimal(tokens) × price_per_million / 10^6` per attempt. Prices live in `fixtures/prices_fixture.json`, labelled FIXTURE, not real pricing. Missing usage makes est_usd null and marks the task total incomplete. It is never counted as $0.

Alternative considered: grading against answer strings. Trade-off: it is simpler, but rounding in the strings causes false negatives.

## Risks, failure handling, cost
- Unknown model ID or missing price → exit 1 before any call.
- Outputs use the staged swap.
- Unit risk: percent-scale leniency can accept a wrong answer when the true value is under 1%. Strict-scale accuracy is reported alongside.
- Cost: $0. The fake provider only.

## Acceptance matrix (all offline)
| ID | Given | When | Then (measurable) | Test / command |
|---|---|---|---|---|
| 02-A | gold 93.5% (exe 0.935) | grade "93.5", "93.5%", "0.935" | per decision 2; "9.35" wrong | test_grader::test_percent_scale |
| 02-A | gold 127.4, answer "127.40" | grade "127.4", "127.404", "127.6" | correct, correct, wrong under the decision 3 tolerance | test_grader::test_tolerance |
| 02-A | negative gold −5.2 | grade "-5.2", "(5.2)", "5.2" | correct, correct, wrong | test_grader::test_negatives |
| 02-A | yes/no gold; wrong units ("5.2%" for plain 5.2 under strict) | grade | yes/no case-insensitive; unit mismatch reported | test_grader::test_yes_no_units |
| 02-B | empty, "ABSTAIN", no number, malformed JSON | grade | abstain / invalid, incorrect, counted | test_grader::test_abstain_invalid |
| 02-C | train+validation labels | build exclusions | rule-based list written; deterministic; no model output used | test_exclusions |
| 02-D | scripted fake provider | bench on a fixture split | one attempt row per call; task totals equal the sum of attempts | test_bench::test_rows_and_totals |
| 02-D | throttled → success; 3× throttled; missing usage; malformed text | bench | retry limit respected; all attempts costed; missing usage → null total, flagged; malformed → invalid, not retried | test_bench::test_retry_usage_malformed |
| 02-E | prompt v1 | build prompt | uses only REQUEST_PROMPT_FIELDS; no ID or label; stable SHA-256 | test_prompt |
| 02-E | unknown model or price | bench | exit 1 before any call | test_bench_cli |
| regression | — | full suite | 00 and 01 tests pass; splits unchanged | unittest discover |

## Ordered tasks
Tests per ID → grader.py → exclusions → prompt.py → providers.py (interface + fake) → bench.py + CLI → fixtures → docs/02-grader.md (rules table) → PROGRESS.md → commit.

## Decisions (one line each: question | options | recommendation)
1. Train is concentrated (one company-year = 71 of 1,000) | cap each company-year at 20 questions per split and re-lock splits now, before any pilot ($0) / keep as is | **cap at 20**
2. Percent scale for a 93.5% gold | accept 93.5 and 0.935 (report strict accuracy too) / accept 93.5 only | **accept both, report strict**
3. Numeric tolerance | half a unit of the answer string's last decimal ("60.3%" ±0.05, "688" ±0.5) / 1% relative | **half unit**

## Change log
- 2026-12-19: drafted.
- 2026-12-19: decision 2 made: accept both percent scales (93.5 and 0.935), report strict-scale accuracy as a secondary metric. In train+validation, 22 of 894 percent golds are under 1%, where the two scales could collide. Decisions 1 and 3 still open.
