# 01 | Full data audit and splits | Done 2026-12-19 (reviewed, gaps fixed)
User outcome and decision supported: one reproducible command audits the landed FinQA files and produces locked question splits: 1,000 train, 500 validation, 500 held-out and 50 pilot. No company-year appears in more than one split. Bedrock pilot (03) and router training (04) can then start on known, clean IDs.

Dependencies and evidence from previous phase: 00 is done (validator, allowlist projection, review queues; 22 tests). Data is landed and verified: data/finqa/manifest.json and data/DATA_STATUS.md.

In scope: audit, quarantine, grouped split, pilot selection, split manifest, G2 from REVIEW 00 (`--source-kind`).
Excluded: grader and unit normalisation (02), any model call or AWS step, editing source files, changing scripts/download_finqa.py (data already verified; its hard-coded counts and moving `main` are documented, not used).

## Facts this spec relies on (measured 2026-12-19)
- Labeled records: train 6,251 / dev 883 / test 1,147. private_test has 919 records, no labels, and 726 of its IDs also appear in test.
- Every `filename` matches `COMPANY/YYYY/page_N.pdf`, and every `id` is `filename-N`. Group key = `COMPANY/YYYY` (YYYY is the report year).
- 799 company-year groups across 137 companies. Group size: median 7, p90 22, max 95.
- 355 groups span more than one official split. Only 31 groups (85 questions) are test-only.
- 73 duplicate (page, question) pairs; 9 questions repeat within a company-year across splits.
- Plain-number answers that disagree with exe_ans: train 934 (585 explained by rounding, 349 not), dev 139 (88 / 51), test 157 (101 / 56).
- Empty answers: train 48, dev 12, test 14. Yes/no exe_ans: train 124, dev 10, test 20.

## Inputs and outputs
`.venv/bin/python -m src.agentroute.audit --data data/finqa --out data/splits --seed 20261219`
| Output (versioned in Git, IDs and counts only, no report text or labels) | Contents |
|---|---|
| data/splits/audit.json | Per file: SHA-256 check, records, unique IDs, field presence, labeled flag, groups. Cross-split overlap matrix (ID, page, company-year). Duplicates. Quarantine counts by reason. |
| data/splits/quarantine.jsonl | One line per quarantined record: `id, source_file, reasons[]` |
| data/splits/split_manifest.json | Seed, source commit, file SHA-256s, rules version, group key definition, exclusion counts, and sorted ID lists for `train`, `validation`, `heldout`, `pilot` |
| prepare `--source-kind {preview,finqa}` (G2) | summary.json records the given kind; default `preview` |

## Design
**Quarantine (excluded from every split, kept in the list with reasons):**
- Q1: empty answer.
- Q2: a plain-number answer that disagrees with exe_ans beyond rounding to the answer's precision.
- Q3: a duplicate (page, normalised question); the first ID in source order is kept.
- Q4: fails the 00 validator.

Percent and yes/no answers are kept; the 02 grader handles them.

**Grouped split (deterministic, seeded):**
1. Held-out: shuffle official-test groups with the seed and take whole groups until there are ≥500 clean test questions. Sample exactly 500 of them. All train/dev records in those groups are excluded ("held-out group").
2. Validation, then train: from the remaining train+dev groups, take whole shuffled groups until ≥500 (then ≥1,000) clean questions, and sample exactly that many. Unused questions in a chosen group stay unused; they never go to another split.
3. Pilot: 50 sampled from train only.
4. private_test is excluded entirely.

Alternative considered: pool all labeled records and regroup, ignoring the official test. Trade-off: it gives more freedom but drops the "held-out = official test" comparability. See decision 1.

## Risks, failure handling, cost
- A checksum mismatch or missing file → exit 1, nothing written.
- Fewer clean questions than a target → exit 1 with counts; never silently shrink a split.
- Outputs are written with the same staged swap as 00.
- The report year is not always the fiscal year. This is documented, not corrected.
- Cost: $0. Offline only, no AWS.

## Acceptance matrix
All checks are offline. Unit tests use small in-memory fixtures. Tests marked "real data" skip with a message if data/finqa is absent.
| ID | Given | When | Then (measurable) | Test / command | Evidence |
|---|---|---|---|---|---|
| 01-A | landed files | audit | each SHA-256 matches manifest.json; counts 6,251 / 883 / 1,147 / 919 read from data, not hard-coded | test_audit::test_integrity (+ real data) | audit.json |
| 01-A | a tampered or missing file | audit | exit 1, one-line reason, no outputs written | test_audit_cli::test_checksum_mismatch | test output |
| 01-B | real data | audit | overlap matrix and duplicate counts equal the facts above; private_test reported unlabeled | test_audit::test_profile_real (real data) | audit.json |
| 01-B | fixture with a repeated ID | audit | detected and reported with stable row keys `file:index` | test_audit::test_repeated_ids | test output |
| 01-C | fixture with one record per Q1–Q4 | audit | each quarantined with the right reason; rounding-only mismatch not quarantined | test_audit::test_quarantine_rules | quarantine.jsonl |
| 01-D | real data, seed 20261219 | audit | exactly 1,000 / 500 / 500 / 50; zero company-year overlap between train, validation and held-out; held-out ⊂ official test; pilot ⊂ train; no quarantined or private_test ID; no train/dev record from a held-out group | test_splits::test_split_invariants (real data) | split_manifest.json |
| 01-D | fixture too small for a target | audit | exit 1 with counts | test_splits::test_insufficient_data | test output |
| 01-E | same seed twice | audit | byte-identical outputs; a different seed gives different IDs | test_audit_cli::test_deterministic | cmp |
| 01-E | outputs | read | manifest has seed, source commit, SHA-256s, rules version, exclusion counts; no report text or label values in any output | test_splits::test_manifest_contents | split_manifest.json |
| 01-F | preview / dev.json | prepare `--source-kind finqa` | summary records `finqa`; default stays `preview`; invalid kind → exit 2 | test_prepare_cli::test_source_kind | summary.json |
| regression | — | full suite | all 00 tests still pass | unittest discover | test output |

## Ordered tasks
Tests per ID → src/agentroute/audit.py (integrity, profile, quarantine) → splits (grouping, sampling) → CLI → prepare `--source-kind` → run on real data → update DATA_STATUS.md and PROGRESS.md → commit.

## Decisions (one line each: question | options | recommendation)
1. Held-out source | A: official test only, dropping train/dev records in those groups / B: pooled regroup | **A**
2. Quarantine the ~456 non-rounding answer mismatches (Q2) | quarantine / keep for the 02 grader | **quarantine** (listed, so 02 can revisit)
3. Commit data/splits (IDs and counts only) to Git | yes / no | **yes**

## Change log
- 2026-12-19: drafted.
- 2026-12-19: accepted with decisions 1A (held-out from official test only), 2 quarantine Q2, 3 commit data/splits. Targets and pilot size are parameters of the library (CLI uses 1,000/500/500/50) so unit tests can use small fixtures.
- 2026-12-19 REVIEW 01 fixes: malformed (list-valued) id/filename no longer crash the audit; non-object records are quarantined as Q4 instead of marking the file unlabeled; repeated-ID row keys use true file indices; real-data test asserts private_test is unlabeled. Locked splits unchanged (byte-identical). 40 tests.
- 2026-12-19 (via spec 02 decision 1): each company-year capped at 20 questions per split; rules version 01.2; splits re-locked. Counts unchanged at 1,000/500/500/50. Largest train group 71 → 20; top-5 train share 26% → 10%.
