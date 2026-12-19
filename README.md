# AgentRoute — AWS Cost-Aware Agent Router
Owner: Manisha Shah | Senior Data Scientist / ML Engineer

## Package status — December 16, 2026
This is a planning and data-startup bundle, not a completed ML project. It includes the editable project blueprint and eight real, reduced FinQA validation examples. The three full official FinQA JSON files could not be transferred into this environment. No synthetic examples or simulated benchmark results are presented as real data.

## Start here
1. Read `docs/Manisha_AgentRoute_AWS_Project_Blueprint.docx`.
2. Inspect `data/sample/finqa_dev_preview.json` (8 real examples; abbreviated context, selected fields only; not suitable for final evaluation).
3. In a network-enabled terminal or SageMaker environment, run `python scripts/download_finqa.py` from this folder. This retrieves and validates all 8,281 official examples, saves them to `data/finqa`, and writes a manifest with hashes. No AWS credentials or Python packages are required for this step.
4. Run `python scripts/inspect_data.py` to verify local data and review basic workload characteristics. The script supports the sample before downloading the full dataset.
5. After verifying AWS account permissions and configuring an AWS Budget alert, optionally upload the complete files to a private S3 bucket using the commands in `docs/AWS_START.md`.
6. Follow the eight-week plan in the blueprint; begin with a small Bedrock pilot and actual cost measurement before scaling to 6,000 planned calls.

## Expected official dataset splits
- train.json — 6,251
- dev.json — 883
- test.json — 1,147

## Important distinctions
The official FinQA data is a source of financial context, questions and reference answers. The 6,000 Bedrock model-task measurements (tokens, latency, correctness and cost) must be generated during the project; they are not part of FinQA and are not included. SEC EDGAR is an optional external validation source; no SEC bulk archives are included. Avoid using `qa.answer`, `qa.exe_ans`, `qa.program`, `qa.gold_inds` or precomputed retrieval/model artifacts as input features. Keep test labels separate from inference inputs and do not tune on the test split.

Source: Chen et al., FinQA: A Dataset of Numerical Reasoning over Financial Data (EMNLP 2021), official repository `https://github.com/czyssrs/FinQA`. License notice included in `data/FINQA_LICENSE.txt`. Source retrieval details in `data/DATA_STATUS.md`.
