# Pilot report: milestone 03 phase A (all-Nova swap)

Run b2bd4f915490fdeb | split pilot | 47 scored tasks (3 excluded) | 3 models | 141 calls | status complete
Region us-east-2 | maxTokens 512 | temperature 0 | prompt v1 | grader 02.2 | prices 2026-12-19 (Price List API)
Estimated spend $0.0508 of a $5 ceiling. Estimates only; billing reconciliation (03-L4) is separate, >= 24 h later.

Claude Haiku 5.5 / Sonnet 5.5 were the planned balanced and premium tiers; both are blocked (AccessDenied "not available for this account"). See runs/03-pilot for that attempt.

## Outcomes per model

| Model | Correct | Strict | Accuracy | Format compliance | Wrong | Abstain | Errors | Est. cost | Cost per correct | Latency p50 / p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|
| us.amazon.nova-micro-v1:0 | 21 | 19 | 0.4468 | 0.9787 | 25 | 1 | 0 | $0.0020 | $0.000094 | 377 / 662 |
| us.amazon.nova-lite-v1:0 | 27 | 24 | 0.5745 | 1.0000 | 19 | 1 | 0 | $0.0034 | $0.000126 | 390 / 568 |
| us.amazon.nova-pro-v1:0 | 34 | 33 | 0.7234 | 1.0000 | 12 | 1 | 0 | $0.0454 | $0.001335 | 431 / 602 |

## Routing headroom (descriptive, pilot only; not a router result)

- At least one model correct: 38 of 47. None correct: 9.
- Only Nova Pro correct: 8. Nova Micro alone already gets 21.
- All 141 calls ended with end_turn (none hit maxTokens). No throttling, no retries.
- Determinism note: Nova Micro scored 22 correct in the earlier run (runs/03-pilot) and 21 here with identical prompts at temperature 0, so single-run differences of 1-2 tasks are noise.

## Phase B re-estimate from actual tokens (development matrix, 1,428 tasks per model)

| Model | Mean input tok | Mean output tok | Expected cost | Worst case (input x1.4, 512 out, 3 attempts) |
|---|---|---|---|---|
| us.amazon.nova-micro-v1:0 | 1143 | 15 | $0.06 | $0.55 |
| us.amazon.nova-lite-v1:0 | 1143 | 16 | $0.10 | $0.94 |
| us.amazon.nova-pro-v1:0 | 1143 | 16 | $1.38 | $12.50 |
| **Total** | | | **$1.54** | **$13.99** |

## Wrong or invalid responses (up to 10 per model, for review)

Gold is shown for review only; it is never sent to a model or used as a router feature. Responses are truncated to 220 characters.

### us.amazon.nova-micro-v1:0

| Task | Outcome | Parsed | Unit | Gold | Response (truncated) |
|---|---|---|---|---|---|
| AAPL/2012/page_38.pdf-2 | wrong | 28300000000 | number | 28.3 | {"answer": 28300000000,"unit":"number"} |
| AES/2015/page_117.pdf-4 | wrong | 21.32 | percent | 19% | {"answer": 21.32, "unit": "percent"} |
| APTV/2014/page_46.pdf-4 | wrong | 8.5 | percent | 8.53% | {"answer":8.5,"unit":"percent"} |
| APTV/2018/page_36.pdf-1 | wrong | 15.47 | percent | -19.53% | {"answer": 15.47, "unit": "percent"} |
| BDX/2018/page_82.pdf-4 | wrong | 363 | number | 388 | {"answer": 363, "unit": "number"} |
| BLK/2016/page_35.pdf-4 | wrong | 10.6 | percent | 5.0% | {"answer": 10.6, "unit": "percent"} |
| CB/2008/page_144.pdf-3 | wrong | 1444 | number | 14448.7 | {"answer": 1444, "unit": "number"} |
| CB/2008/page_216.pdf-2 | wrong | -32.55 | percent | -30.2% | {"answer": -32.55, "unit": "percent"} |
| ETR/2004/page_261.pdf-2 | wrong | 2.1 | number | 1.2 | {"answer": 2.1, "unit": "number"} |
| ETR/2004/page_86.pdf-2 | wrong | 142673 | number | 742.7 | {"answer":142673,"unit":"number"} |

### us.amazon.nova-lite-v1:0

| Task | Outcome | Parsed | Unit | Gold | Response (truncated) |
|---|---|---|---|---|---|
| AAPL/2012/page_38.pdf-2 | wrong | 51.7 | percent | 28.3 | {"answer": 51.7, "unit": "percent"} |
| AMT/2005/page_56.pdf-1 | wrong | 35.7 | number | 35.6 | {"answer": 35.7, "unit": "number"} |
| APTV/2018/page_36.pdf-1 | wrong | 19.53 | percent | -19.53% | {"answer": 19.53, "unit": "percent"} |
| BDX/2018/page_82.pdf-4 | wrong | 488 | number | 388 | {"answer": 488, "unit": "number"} |
| BLK/2016/page_35.pdf-4 | wrong | 4.9 | percent | 5.0% | {"answer": 4.9, "unit": "percent"} |
| CB/2008/page_144.pdf-3 | wrong | 14447 | number | 14448.7 | {"answer": 14447, "unit": "number"} |
| ETR/2004/page_86.pdf-2 | wrong | 1023827 | number | 742.7 | {"answer": 1023827, "unit": "number"} |
| EW/2014/page_68.pdf-1 | wrong | 23.7 | number | -23.7 | {"answer": 23.7, "unit": "number"} |
| GIS/2019/page_53.pdf-1 | wrong | -2.5 | number | -4.5 | {"answer": -2.5, "unit": "number"} |
| GPN/2010/page_41.pdf-1 | wrong | 0.933 | ratio | 92.6% | {"answer": 0.933, "unit": "ratio"} |

### us.amazon.nova-pro-v1:0

| Task | Outcome | Parsed | Unit | Gold | Response (truncated) |
|---|---|---|---|---|---|
| AMT/2005/page_56.pdf-1 | wrong | 35.7 | number | 35.6 | {"answer": 35.7, "unit": "number"} |
| APTV/2018/page_36.pdf-1 | wrong | 10.33 | percent | -19.53% | {"answer": 10.33, "unit": "percent"} |
| BLK/2016/page_35.pdf-4 | wrong | 5.5 | percent | 5.0% | {"answer": 5.5, "unit": "percent"} |
| ETR/2004/page_160.pdf-2 | wrong | 14.14 | percent | 17.8% | {"answer": 14.14, "unit": "percent"} |
| ETR/2004/page_86.pdf-2 | wrong | 742733 | number | 742.7 | {"answer": 742733, "unit": "number"} |
| GPN/2015/page_83.pdf-1 | wrong | 28 | number | -172 | {"answer": 28, "unit": "number"} |
| INTC/2013/page_86.pdf-2 | wrong | -29 | number | -31 | {"answer": -29, "unit": "number"} |
| LMT/2010/page_39.pdf-1 | abstain | None | percent | -5.3% | {"answer": null, "unit": "percent"} |
| MAS/2018/page_60.pdf-1 | wrong | 271 | number | 273 | {"answer": 271, "unit": "number"} |
| MMM/2005/page_36.pdf-1 | wrong | 24.6 | percent | 25.45% | {"answer": 24.6, "unit": "percent"} |

