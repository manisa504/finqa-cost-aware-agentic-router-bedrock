# Data status

**Status (2026-12-19): the full official FinQA data is in place and verified. Milestone 01 audit done: splits locked in `data/splits/`.**

## What is where
| Path | What | In Git |
|---|---|---|
| `data/finqa/train.json` | 6,251 labeled records | no |
| `data/finqa/dev.json` | 883 labeled records | no |
| `data/finqa/test.json` | 1,147 labeled records | no |
| `data/finqa/private_test.json` | 919 records, **no labels** (question only) | no |
| `data/finqa/manifest.json` | SHA-256, Git blob IDs, counts and source for each file | yes |
| `data/raw/FinQA-main.zip` | Upstream repo archive, commit `0f16e28`, the source of the files above | no |
| `data/sample/finqa_dev_preview.json` | The first 8 records of dev.json, abbreviated; used for milestone 00 tests only | yes |

## How the files were verified
- The files were extracted from `data/raw/FinQA-main.zip` (zip integrity test passed).
- The same day, `scripts/download_finqa.py` was run into a scratch folder against upstream `main`. The SHA-256 of train, dev and test was **identical** to the extracted copies, and the downloader's count and schema checks passed (8,281 records).
- dev.json's Git blob ID `970f239f…` matches the blob ID the preview was taken from.
- No file has duplicate IDs. train, dev and test share no IDs.
- All 8,281 labeled records pass the milestone 00 validator.

Rebuild from nothing: `unzip -oqj data/raw/FinQA-main.zip 'FinQA-main/dataset/*.json' -d data/finqa`, then compare with the hashes in `manifest.json`. Without the zip, run `.venv/bin/python scripts/download_finqa.py`, which fetches only train, dev and test.

## Splits (milestone 01)
`.venv/bin/python -m src.agentroute.audit --data data/finqa --out data/splits --seed 20261219`
- Locked: train 1,000 / validation 500 / held-out 500 (official test only) / pilot 50 (from train). No company-year appears in more than one of these, and each contributes at most 20 questions to a split (re-locked 2026-12-19, rules 01.2).
- Grader exclusions (`data/grading/grader_exclusions.json`, by rule from labels only): train 54, validation 18, held-out 23. See docs/02-grader.md.
- Quarantined 598 records (`data/splits/quarantine.jsonl`, with reasons): 74 empty answers, 456 answer mismatches beyond rounding, 73 duplicate questions on the same page. Some records hit two rules.
- Excluded: all 919 private_test records; 1,283 clean train/dev questions that share a company-year with the held-out groups.
- `data/splits/` is in Git and holds IDs, counts and hashes only.

## Issues found on landing (resolved by milestone 01)
1. **Company-year overlap across official splits.** No page appears in two splits, but the same company and fiscal year does: 197 train/dev pairs, 243 train/test pairs, 93 dev/test pairs. The roadmap requires grouping by company and fiscal year, so the official splits cannot be used as-is.
2. **private_test.json has no labels.** 726 of its IDs also appear in test.json. Proposal: exclude it from all scoring.
3. **Answer vs. executed-answer disagreement is common.** Under the strict 0.00001 tolerance: 934 in train, 139 in dev, 157 in test. About 63% of them are explained by rounding `exe_ans` to the answer's precision. The remaining ~37% (about 345 in train) are real disagreements or unit issues. Percent answers make up about 55% of each split. Milestone 02's grader rules must handle both.
4. **Real records carry many leakage fields:** qa `explanation`, `steps`, `gold_inds`, `program_re`, `model_input`, `tfidftopn`, plus top-level `table_retrieved*` and `text_retrieved*`. Milestone 00's allowlist already drops them all.

## Licensing and handling
FinQA is MIT-licensed (`data/FINQA_LICENSE.txt`). Review the terms for the underlying financial report excerpts before redistributing publicly. Downloaded text is untrusted input: it is parsed as JSON only and never executed.
