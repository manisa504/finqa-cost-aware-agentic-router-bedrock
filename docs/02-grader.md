# Milestone 02: grading rules and offline benchmark

The grading rules are frozen at grader version `02.2`, before any real model output. Changing them means a new version and re-running everything.

## What the model is asked for (prompt v1)
`{"answer": <number, or "yes"/"no">, "unit": "percent" | "ratio" | "number" | "none"}`. To abstain: `{"answer": null, "unit": "none"}`.

The prompt contains only the question and report context. It never includes the ID or any label.

## How an answer is graded
| Situation | Rule |
|---|---|
| Gold value | `exe_ans`, the executed program result. The rounded answer string is also accepted. |
| Tolerance | Half a unit of the answer string's last decimal: "60.3%" → ±0.05, "127.40" → ±0.005, "688" → ±0.5 |
| Percent gold, unit `percent` or `number` | Compared as written |
| Percent gold, unit `ratio` | Multiplied by 100, then compared |
| Reading the reply | The first JSON object with an `answer` key, ignoring surrounding text. Otherwise (fallback), the number after the last "answer is / answer: / answer ="; with no such phrase, the last number in the text. |
| Percent gold, no unit (fallback) | Either form accepted; counted as not strict |
| Plain-number gold, unit `percent` or `ratio` | Compared as written, flagged `unit_mismatch`, not strict |
| Yes/no gold | Case-insensitive match |
| Signs | `-5.2`, `(5.2)` and `−5.2` are negative; the sign must match |
| Empty, null or "ABSTAIN" | `abstain`: incorrect, stays in the denominator |
| No parseable answer | `invalid`: incorrect, stays in the denominator |
| Provider error after retries | `error`: incorrect |

Reported per model:
- accuracy
- strict accuracy (no scale change, no unit mismatch)
- format compliance (valid JSON with a unit, or the prescribed abstain form)
- outcome counts
- total estimated cost
- cost per correct answer (null when undefined)

## Labels excluded from scoring
`data/grading/grader_exclusions.json` is produced by rule from the labels alone, before any model run:
- train: 54 of 1,000 excluded
- validation: 18 of 500 excluded
- held-out: 23 of 500 excluded

Reasons:
- `exe_ans` is not numeric.
- The answer string doesn't parse as a number.
- The label's two forms disagree by more than half a unit or 1%.

The benchmark refuses to run if this file was built for a different split manifest.

## Benchmark harness
```bash
.venv/bin/python -m src.agentroute.exclusions --data data/finqa --splits data/splits/split_manifest.json --out data/grading
.venv/bin/python -m src.agentroute.bench --split pilot --script fixtures/fake_script_demo.json \
  --prices fixtures/prices_fixture.json --models fake-economy,fake-premium --out build/bench-fake
```
- Writes `attempts.jsonl` (one row per call), `tasks.jsonl` (totals per task and model) and `run.json` (metrics per model).
- Retries: at most 2, only on `throttled` or `transient` errors. Malformed answers are graded, not retried. A provider exception is logged as error `exception` and not retried.
- Missing token usage makes the cost null, never $0.
- The held-out split is refused until milestone 06.
- All prices in `fixtures/` are placeholders, not real pricing. The demo script's fake model always abstains: it shows the mechanics, not performance.
