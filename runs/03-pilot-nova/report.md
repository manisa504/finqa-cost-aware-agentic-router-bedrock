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

Failure list without gold answers or response text, to keep raw data out of Git. The full version (gold and response excerpts) is in report_local.md, which is git-ignored and was reviewed by Manisha on 2026-12-19.

### us.amazon.nova-micro-v1:0

| Task | Outcome | Parsed | Unit |
|---|---|---|---|
| AAPL/2012/page_38.pdf-2 | wrong | 28300000000 | number |
| AES/2015/page_117.pdf-4 | wrong | 21.32 | percent |
| APTV/2014/page_46.pdf-4 | wrong | 8.5 | percent |
| APTV/2018/page_36.pdf-1 | wrong | 15.47 | percent |
| BDX/2018/page_82.pdf-4 | wrong | 363 | number |
| BLK/2016/page_35.pdf-4 | wrong | 10.6 | percent |
| CB/2008/page_144.pdf-3 | wrong | 1444 | number |
| CB/2008/page_216.pdf-2 | wrong | -32.55 | percent |
| ETR/2004/page_261.pdf-2 | wrong | 2.1 | number |
| ETR/2004/page_86.pdf-2 | wrong | 142673 | number |

### us.amazon.nova-lite-v1:0

| Task | Outcome | Parsed | Unit |
|---|---|---|---|
| AAPL/2012/page_38.pdf-2 | wrong | 51.7 | percent |
| AMT/2005/page_56.pdf-1 | wrong | 35.7 | number |
| APTV/2018/page_36.pdf-1 | wrong | 19.53 | percent |
| BDX/2018/page_82.pdf-4 | wrong | 488 | number |
| BLK/2016/page_35.pdf-4 | wrong | 4.9 | percent |
| CB/2008/page_144.pdf-3 | wrong | 14447 | number |
| ETR/2004/page_86.pdf-2 | wrong | 1023827 | number |
| EW/2014/page_68.pdf-1 | wrong | 23.7 | number |
| GIS/2019/page_53.pdf-1 | wrong | -2.5 | number |
| GPN/2010/page_41.pdf-1 | wrong | 0.933 | ratio |

### us.amazon.nova-pro-v1:0

| Task | Outcome | Parsed | Unit |
|---|---|---|---|
| AMT/2005/page_56.pdf-1 | wrong | 35.7 | number |
| APTV/2018/page_36.pdf-1 | wrong | 10.33 | percent |
| BLK/2016/page_35.pdf-4 | wrong | 5.5 | percent |
| ETR/2004/page_160.pdf-2 | wrong | 14.14 | percent |
| ETR/2004/page_86.pdf-2 | wrong | 742733 | number |
| GPN/2015/page_83.pdf-1 | wrong | 28 | number |
| INTC/2013/page_86.pdf-2 | wrong | -29 | number |
| LMT/2010/page_39.pdf-1 | abstain | None | percent |
| MAS/2018/page_60.pdf-1 | wrong | 271 | number |
| MMM/2005/page_36.pdf-1 | wrong | 24.6 | percent |

