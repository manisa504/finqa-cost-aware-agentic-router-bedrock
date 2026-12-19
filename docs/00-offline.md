# Milestone 00: offline preparation walkthrough

This step turns the 8 FinQA preview records into two separate files:
- `requests.jsonl`: what a model or router may see.
- `labels.jsonl`: the grading keys, which only the offline grader reads.

It runs fully offline: no network, no AWS calls and no third-party packages. The source file is only read, never edited.

## Run it

```bash
.venv/bin/python -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview
.venv/bin/python -m unittest discover -s tests -v
```

The system `python3` on this machine is 3.10, which is too old; the spec requires 3.11 or newer. The `.venv` interpreter is 3.12.

| File | Contents |
|---|---|
| `build/preview/requests.jsonl` | One line per record, in source order: exactly `id, question, pre_text, table, post_text` |
| `build/preview/labels.jsonl` | One line per record, same order and IDs: exactly `id, answer, exe_ans, program`, copied verbatim |
| `build/preview/summary.json` | Source name and SHA-256, record count, unique ID count, `source_kind`, tolerance and review queues |

Running the command again gives byte-identical files.

Exit codes:
- `0`: success.
- `1`: invalid input or an unsafe output directory. You get one diagnostic line per problem on stderr.
- `2`: usage error.

The whole input is checked before anything is written. A failed run leaves the previous `build/preview` untouched.

## Example request

This is record `V/2008/page_17.pdf-1` exactly as it appears in `requests.jsonl`, pretty-printed for reading:

```json
{
  "id": "V/2008/page_17.pdf-1",
  "question": "what is the average payment volume per transaction for american express?",
  "pre_text": [],
  "table": [
    ["company", "payments volume ( billions )", "total volume ( billions )", "total transactions ( billions )", "cards ( millions )"],
    ["visa inc. ( 1 )", "$ 2457", "$ 3822", "50.3", "1592"],
    ["mastercard", "1697", "2276", "27.0", "916"],
    ["american express", "637", "647", "5.0", "86"],
    ["discover", "102", "119", "1.6", "57"],
    ["jcb", "55", "61", "0.6", "58"],
    ["diners club", "29", "30", "0.2", "7"]
  ],
  "post_text": []
}
```

The gold answer, executed answer and reasoning program for this record are left out on purpose. They exist only in `labels.jsonl`. `tests/test_docs.py` fails if any preview record's gold values appear in this file. It also fails if this example no longer matches what the code produces.

## Why leakage matters here

Label leakage means information that is only known after a task is graded ends up in a model's input or in the router's features. In this project, leakage would make the measured accuracy and cost savings invalid.

FinQA records contain several such fields:
- `qa.answer` and `qa.exe_ans`: the final answer.
- `qa.program`: the exact arithmetic that solves the question.
- `gold_inds`: which sentences and table rows hold the evidence.
- `model_input`: retrieval output from the original paper.

Any of these in a prompt would make a cheap model look as good as an expensive one. Any of these in the router's features would teach it to predict difficulty from the answer key. Either way, the cost-per-correct-task result would be inflated.

The controls:
1. **Allowlist, not denylist.** A request is built by picking five fields. Known label fields are never deleted one by one. A field that upstream adds later, such as a new `qa.explanation`, therefore cannot slip through. `tests/test_prepare.py::test_sentinel_not_in_requests` puts a unique marker string into `gold_inds`, `model_input`, `filename`, nested `qa` metadata and an unknown top-level key, then checks that the marker appears in none of the outputs.
2. **Prompt contract.** `REQUEST_PROMPT_FIELDS = (question, pre_text, table, post_text)` lists the only fields a later prompt may contain. `id` stays in requests as a join key only. IDs such as `ETR/2011/page_341.pdf-3` encode the company, year and page, so they must not reach a model or become a router feature without a deliberate decision.
3. **Separate files.** Grading keys go to a different file, which milestones 04 and 05 never read when routing.
4. **Typed inputs.** Text lines and table cells must be strings. Duplicate JSON keys are rejected, because Python's `json` would otherwise keep the last value without warning, letting a second `question` slip in.

## Review queues (flag, never fix)

`summary.json` sorts the records into three queues.

- **`answer_exe_mismatch`**: the answer is a plain number (for example `12.5`) and differs from `exe_ans` by more than 0.00001. The comparison uses `Decimal` and an absolute difference. On the preview this queue is `ETR/2011/page_341.pdf-3`.
- **`unit_review`**: the answer ends in `%`. These are not compared, because upstream percentage scale is inconsistent. Some executed answers are fractions (×0.01), some are already percentages, and one looks like a lost decimal point. On the preview this queue holds 5 IDs: C/2017, DVN/2007, ETR/2004, JPM/2008 and PNC/2013. The grader in milestone 02 must set a unit policy before any scoring.
- **`non_numeric_review`**: everything else, such as `$`, commas or yes/no answers. On the preview this queue is empty.

Flagged labels are copied unchanged. The router's training target in milestone 04 comes from grading against these labels, so a silent "correction" would bias that target without anyone being able to see it.
