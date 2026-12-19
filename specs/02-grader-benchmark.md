# 02 | Grader and offline benchmark | Done 2026-12-19 (reviewed, gaps fixed)
User outcome and decision supported: a frozen, tested grader and an offline benchmark harness. A fake model provider produces per-attempt rows and per-task totals, including cost from price fixtures. Milestone 03 then only swaps in Bedrock. Grading rules are locked before any real model output exists.

Dependencies and evidence: 00 (allowlist requests, `REQUEST_PROMPT_FIELDS`) and 01 (locked splits in data/splits, quarantine list). 40 tests green.

In scope: the company-year cap from decision 1 (a change to 01, with splits re-locked), answer parsing, gold normalisation, grading rules, label exclusion policy, prompt template v1, a provider interface with a fake provider, price and latency fixtures, the attempt/task log schema, retries, and the benchmark CLI.
Excluded: any real model call or AWS step, routing (04/05), tuning anything on held-out outcomes. The bench refuses the held-out split until 06.

## Facts (train + validation only, 1,500 questions; held-out labels not inspected)
- Percent answers: 894 (60%). Their exe_ans is a fraction (0.935 for "93.5%") in 778 cases, already a percentage number in 27, and inconsistent with the answer string at its own precision in 89.
- Plain-number answers: 537, of which 55 are negative. Decimal places: 0 dp 280, 1 dp 166, 2 dp 83, 3 dp 8.
- Other: 69. Of these, 35 are yes/no, and the rest include "$ 1.01", ".4", "2458.3 million" and stray text such as "[22] : we di…".

## Inputs and outputs
```
.venv/bin/python -m src.agentroute.exclusions --data data/finqa --splits data/splits/split_manifest.json --out data/grading
.venv/bin/python -m src.agentroute.bench --split pilot --script <fixture> --prices fixtures/prices_fixture.json --models <ids> --out build/bench-fake
```
| Output | Contents |
|---|---|
| data/grading/grader_exclusions.json (in Git) | IDs from every split excluded from scoring as ambiguous labels, with reasons. Computed by rule from labels only, before any model output. |
| attempts.jsonl | One row per model call: experiment_id, task_id, model_id, attempt, prompt_version, prompt_sha256, input_tokens, output_tokens, latency_ms, stop_reason, error_type, response_sha256, parsed_answer, declared_unit, format, outcome, correct, strict_correct, est_usd |
| tasks.jsonl | One row per (task, model): attempts, total input/output tokens, total latency, total est_usd (null if any usage is missing), usage_complete, final outcome, correct, strict_correct, format |
| run.json | Experiment ID, split, model IDs, prompt and grader versions, price fixture SHA-256 and label, retry policy, counts, and per model: accuracy, strict accuracy, format compliance, total est_usd, cost per correct (null if undefined) |

## Design
**Gold value.**
- exe_ans "yes"/"no" → yes/no gold.
- Otherwise the gold value is `exe_ans`, the executed program result. The answer string's number `a` is kept too, because answer strings are rounded.
- A gold counts as percent when the answer string ends in `%`. For percent golds, the percentage-number value is whichever of exe_ans×100 or exe_ans is closer to `a`.
- If `a` cannot be parsed, or the gold value disagrees with `a` by more than max(half unit of `a`, 1% relative), the label is ambiguous: excluded from scoring and listed.

**Prediction parsing (decision 2).**
- The model is asked for JSON `{"answer": <number or "yes"/"no">, "unit": "percent" | "ratio" | "number" | "none"}`.
- The first JSON object in the text with an `answer` key is used, ignoring any surrounding text. If there is none, the number right after the last "answer is / answer: / answer =" is used; with no such phrase, the last number in the text. A trailing `%` counts as a declared percent; otherwise there is no unit. This is marked `format: fallback`.
- `$`, commas and spaces are stripped. `(5.2)`, `-5.2` and `−5.2` are negative. Magnitude words (million, billion, thousand) are ignored, and the number is compared as written, in the table's units.

**Correct if (decision 3: tolerance = half a unit of the answer string's last decimal; "60.3%" → ±0.05, "688" → ±0.5).** The prediction must be within tolerance of the gold value or of `a`, and the sign must match.

| Gold | Declared unit | Value compared |
|---|---|---|
| percent | percent or number | as written |
| percent | ratio | ×100 |
| percent | none (fallback) | as written or ×100, either accepted |
| number | any | as written; a percent or ratio unit is flagged `unit_mismatch` |

- Yes/no: case-insensitive match; a JSON boolean maps to yes/no.
- An empty, null or "ABSTAIN" answer → `abstain`. Unparseable → `invalid`. Both are incorrect and stay in the denominator. A provider error after retries → `error`, also incorrect.
- `strict_correct`: the value as written matches, with no scale change and no unit mismatch.
- Format compliance = the share of final attempts with valid JSON and either a declared unit or the prompt's own abstain form `{"answer": null, ...}`.

**Exclusion policy.** Records quarantined in 01, plus `grader_exclusions.json`, are fixed before scoring and never changed after any model run. Excluded tasks are not sent to any model.

**Provider interface.** `invoke(model_id, prompt, *, task_id, attempt) -> Response(text, input_tokens, output_tokens, latency_ms, stop_reason, error_type)`. The fake provider is scripted per (task, model, attempt) from a JSON fixture, with an optional default, and never touches the network. An unscripted call returns error_type `unscripted`, which is not retried.

**Retries.** At most 2 retries, only on `throttled` or `transient` errors. Malformed responses are graded, not retried. Every attempt is logged and costed.

**Cost.** `Decimal(tokens) × price_per_million / 10^6` per attempt. Prices live in `fixtures/prices_fixture.json`, labelled FIXTURE, not real pricing. Missing usage makes est_usd null and marks the task total incomplete. It is never counted as $0.

**Split cap (decision 1).** Each company-year contributes at most 20 questions to any split, sampled with the seed. The audit records `group_cap`, and the splits are re-locked. Rules version 01.2.

Alternative considered: grading against answer strings only. Trade-off: it is simpler, but rounding in the strings causes false negatives.

## Risks, failure handling, cost
- Unknown model ID or missing price → exit 1 before any call. Asking for the held-out split → exit 1.
- Outputs use the staged swap.
- A model can declare the wrong unit. That counts as wrong, which is intended.
- Cost: $0. The fake provider only.

## Acceptance matrix (all offline)
| ID | Given | When | Then (measurable) | Test / command |
|---|---|---|---|---|
| 02-A | gold 93.5% (exe 0.935) | grade 93.5 percent, 0.935 ratio, "0.935" fallback, "93.5%" text, 0.935 percent, 9.35 | correct, correct, correct (not strict), correct, wrong, wrong | test_grader::test_percent_scale |
| 02-A | gold 127.4, answer "127.40" | grade 127.4, 127.404, 127.6 | correct, correct, wrong | test_grader::test_tolerance |
| 02-A | gold −5.2 | grade "-5.2", "(5.2)", "−5.2", "5.2" | correct ×3, wrong | test_grader::test_negatives |
| 02-A | yes/no gold; plain gold 5.2 declared percent | grade | case-insensitive yes/no; unit_mismatch flagged, not strict | test_grader::test_yes_no_units |
| 02-B | empty, "ABSTAIN", null, no number, broken JSON | grade | abstain / invalid, incorrect | test_grader::test_abstain_invalid |
| 02-C | fixture labels; real splits | build exclusions | rule-based reasons; deterministic; written before any bench run | test_exclusions |
| 02-D | scripted fake provider | bench on a fixture split | one attempt row per call; task totals equal the sum of attempts; run.json metrics match the rows | test_bench::test_rows_and_totals |
| 02-D | throttled → success; 3× throttled; missing usage; malformed text | bench | at most 3 attempts; all attempts costed; missing usage → null total, flagged; malformed → invalid, not retried | test_bench::test_retry_usage_malformed |
| 02-E | prompt v1 | build prompt | uses only REQUEST_PROMPT_FIELDS; no ID or label; stable SHA-256 | test_prompt |
| 02-E | unknown model or price; held-out split | bench CLI | exit 1 before any call, no output | test_bench::test_cli_guards |
| 02-F | real data, cap 20 | audit | every company-year ≤ 20 per split; other 01 invariants hold | test_splits (real data) |
| regression | — | full suite | 00 and 01 tests pass | unittest discover |

## Ordered tasks
Tests per ID → cap in audit.py and re-lock splits → grader.py → exclusions.py → prompt.py → providers.py → bench.py + CLI → fixtures → docs/02-grader.md → PROGRESS.md → commit.

## Decisions
All made (2026-12-19): 1 cap each company-year at 20 per split; 2 the model declares a unit, both scales accepted only when it does not, strict accuracy and format compliance reported; 3 half-unit tolerance.

## Change log
- 2026-12-19: drafted.
- 2026-12-19: decision 2 first set to "accept both scales". Revised the same day: the model declares the unit, leniency applies only as a fallback, and format compliance is reported. (The earlier "under 1%" framing understated the ambiguity, which applies to every percent gold when the unit is unknown.)
- 2026-12-19: decisions 1 (cap 20) and 3 (half unit) made; accepted.
- 2026-12-19 BUILD: the format-compliance rule now counts the prompt's own abstain form as compliant. The demo run found this; test added.
- 2026-12-19 REVIEW 02 fixes (grader 02.2): plain-text replies use the number after the last "answer" phrase (G1; with no phrase, the last number is still used and this is documented); the first valid JSON object is found even with surrounding braces (G2); the experiment ID includes the provider config and exclusions hashes (G3); a provider exception becomes an unretried `exception` error row instead of losing the run (G4 partial; per-call persistence and resume are required in 03). Exclusions regenerated: only grader_version changed. 62 tests.
