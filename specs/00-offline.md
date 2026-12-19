# 00 | Offline vertical slice | Done 2026-12-19 (reviewed, gaps fixed)
Manisha can turn eight preview questions into safe inference payloads and separate grading keys on a clean machine. No network, AWS, training, downloading or editing raw examples.
Run from root with Python 3.11+. Baseline commands are python3 scripts/inspect_data.py and python3 -m unittest discover -s tests -v.
Implement python3 -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview
Use a library function for validation and projection. Prefer explicit field selection to deleting known labels. Add CLI tests using temporary directories. Add generated outputs to .gitignore.
## Acceptance
- 00-A Valid input produces eight lines each in requests.jsonl and labels.jsonl, joined one-to-one by id. Preserve source order. Each request has exactly id, question (qa.question), pre_text, table and post_text. Each label has id, answer, exe_ans and program from qa. Preserve types and original values.
- 00-B Inject gold_inds, arbitrary nested qa metadata and model_input containing a unique sentinel. Assert no sentinel or extra field appears in requests. Reject non-string text elements or table cells. Only question and report context may enter a later model prompt.
- 00-C Duplicate IDs, empty questions, invalid JSON or missing tables exit nonzero with short diagnostics. Validate before writing. Do not replace a previous valid output on validation failure.
- 00-D summary.json records source SHA-256, record count, unique IDs, source_kind=preview and review IDs. Flag ETR/2011/page_341.pdf-3 by comparing plain numeric answer 18.6 with exe_ans 19.2 using decimal tolerance 0.00001. Route percentages to separate unit review. Never silently rewrite the source.
- 00-E Repeating the command yields byte-identical files. Run all tests and record observed counts in PROGRESS.md. Include one example request and explanation of leakage in docs, excluding gold values.

## Clarifications (approved 2026-12-19)
Environment: the default python3 on this machine is 3.10.13. Use `.venv/bin/python` (3.12.13, stdlib only).
1. Tolerance (00-D): parse answer and exe_ans as `Decimal` (exe_ans via `str()`), flag when `|answer − exe_ans| > 0.00001` (absolute).
2. Answer classes (00-D): plain numeric = `^-?\d+(\.\d+)?$` after stripping whitespace; ending in `%` → `unit_review`; anything else → `non_numeric_review`. Only plain numeric answers are compared. Review lists keep source order.
3. Percent scale is inconsistent upstream (93.5% → 0.935, 24.69% → 24.69136, 3044% → 30.44323). 00 flags only; normalization belongs to the 02 grader.
4. Duplicate keys inside any JSON object are rejected (`object_pairs_hook`); `json` would otherwise silently keep the last value.
5. Validation: top level is a non-empty list of objects. Each record: non-empty string `id`; `qa` object; non-blank string `qa.question`; `pre_text` and `post_text` are lists of str; `table` is a non-empty list of non-empty lists of str; `qa.answer`, `qa.exe_ans`, `qa.program` present. All errors are collected before exit. Label-less test splits are a milestone 01 decision.
6. Exit codes: 0 success, 1 validation/input error, 2 usage error. Diagnostics go to stderr, one line each: `record <index> id=<id>: <rule>`. Untrusted content is not echoed beyond the ID, truncated to 80 characters.
7. Atomicity: validate fully, write into a staging directory beside `--out`, then swap it in (old dir renamed aside, staging renamed in, old removed). A failure leaves the previous output byte-identical and leaves no staging directory behind.
8. Determinism: UTF-8, `\n` line endings, fixed key order. JSONL uses `ensure_ascii=False` and compact separators; summary.json uses `indent=2, sort_keys=True` and a trailing newline. No timestamps or absolute paths; summary records the source basename and SHA-256.
9. `id` encodes ticker, year and page. It stays in requests only as a join key. `REQUEST_PROMPT_FIELDS = (question, pre_text, table, post_text)` is the contract for what a later prompt may contain. `filename` is excluded by the allowlist.
10. Module path: `src` is an implicit namespace package; proper packaging is deferred to 04/07.

## Acceptance matrix
All checks are offline. Adversarial records are built in memory from deep copies of preview rows; the fixture is never edited. CLI tests run `sys.executable -m src.agentroute.prepare` in temporary directories.

| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 00-A | preview (8 records) | prepare | 8 lines in each file; ids equal, unique, source order | tests/test_prepare.py::test_counts_and_join | build/preview/*.jsonl |
| 00-A | preview | prepare | request keys exactly {id, question, pre_text, table, post_text}; question == qa.question | ::test_request_exact_keys | build/preview/requests.jsonl |
| 00-A | preview | prepare | label keys exactly {id, answer, exe_ans, program}; values and types equal source (688 int, "127.40" str) | ::test_label_values_and_types | build/preview/labels.jsonl |
| 00-B | sentinel in gold_inds, nested qa metadata, model_input, filename, extra top-level key | prepare | sentinel absent from serialized requests; no extra keys in requests or labels | ::test_sentinel_not_in_requests | test output |
| 00-B | int in pre_text/post_text; None/float table cell | validate | error per case | ::test_rejects_non_string_text_and_cells | test output |
| 00-B | — | import | REQUEST_PROMPT_FIELDS == (question, pre_text, table, post_text), excludes id | ::test_prompt_fields_contract | test output |
| 00-C | duplicate id; blank question; invalid JSON; missing table; duplicate JSON key | CLI | exit 1, one-line stderr naming the rule | tests/test_prepare_cli.py::test_invalid_inputs_exit_nonzero | test output |
| 00-C | previous valid output | invalid CLI run on same --out | files byte-identical; no staging dir | ::test_failure_preserves_previous_output | test output |
| 00-D | preview | prepare | sha256 matches, record_count 8, unique_ids 8, source_kind "preview" | tests/test_review.py::test_summary_fields | build/preview/summary.json |
| 00-D | preview; boundary pairs | review | mismatch == [ETR/2011/page_341.pdf-3]; diff 0.00001 passes, 0.000011 flagged | ::test_flags_etr_mismatch | build/preview/summary.json |
| 00-D | preview | review | unit_review == 5 percent IDs in source order; none in mismatch | ::test_percent_routed_to_unit_review | build/preview/summary.json |
| 00-D | preview | prepare | input SHA-256 unchanged | ::test_source_never_modified | test output |
| 00-E | preview | two CLI runs to separate dirs | all 3 files byte-identical | tests/test_prepare_cli.py::test_byte_identical_reruns | test output, cmp |
| 00-E | docs/00-offline.md | read | contains example request and "leakage"; none of that record's answer/exe_ans/program | tests/test_docs.py::test_doc_example_has_no_gold | docs/00-offline.md |
| 00-E | full suite | run | counts recorded | manual | PROGRESS.md |
| regression | preview | starter test | passes | tests/test_starter.py | test output |

## Ordered tasks
Failing tests per ID → schema.py → review.py → prepare.py → docs/00-offline.md → add build/ to .gitignore → targeted tests → full suite → CLI twice + cmp → PROGRESS.md.

## Open decisions and change log
- 2026-12-19: clarifications 1–10 and acceptance matrix added; status set to Accepted. Original acceptance text unchanged.
- 2026-12-19 REVIEW 00 fixes: ids must be printable with no leading/trailing whitespace (G1, G3); diagnostics replace every non-printable character in an ID, including Unicode line breaks (G1); tests added for swap rollback and the 20-line diagnostic cap (G4). 22 tests.
- Deferred to 01: download_finqa.py pins moving `main`, hard-codes counts, requires exe_ans in test, does not fail on cross-split overlap. data/raw/FinQA-main.zip (upstream commit 0f16e28) available as a second provenance source.
