# AgentRoute — AWS Cost-Aware Agent Router
Owner: Manisha Shah | Senior Data Scientist / ML Engineer

AgentRoute learns which foundation model on Amazon Bedrock is the cheapest one able to answer a financial question correctly. It routes each question to that model and escalates or abstains when needed. The target metric is cost per correct answer, with no material loss of accuracy.

## Status (2026-12-19)
- **Milestone 00 (offline preparation):** done.
- **Milestone 01 (data audit and splits):** done. Splits locked in `data/splits/`.
- **Milestone 02 (grader and offline benchmark):** built, review pending. Rules in `docs/02-grader.md`.
- **Data:** full official FinQA splits are in place and verified against upstream. See `data/DATA_STATUS.md`.
- **Results:** none yet. No model results, AWS resources or benchmark numbers exist, and no synthetic results are shown as real.

## Quick start
```bash
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m src.agentroute.prepare --input data/sample/finqa_dev_preview.json --out build/preview
.venv/bin/python scripts/inspect_data.py
```
Use `.venv/bin/python`. The system Python on this machine is 3.10, and the project needs 3.11 or newer.

## Layout
| Path | Purpose |
|---|---|
| `CLAUDE.md`, `START_HERE.md` | Working rules and the prompts used to drive milestones |
| `PROGRESS.md` | Current status and a log of each milestone, with evidence |
| `specs/` | Roadmap, one spec per milestone, and the spec template |
| `src/agentroute/` | Library code |
| `tests/` | Offline tests (stdlib `unittest`) |
| `docs/` | Milestone walkthroughs, AWS checklist, project blueprint (background) |
| `data/` | Preview fixture, official FinQA splits (not in Git), provenance |

## Data rules
FinQA supplies questions, report context and reference answers. The Bedrock measurements (tokens, latency, correctness, cost) will be produced by this project, not taken from FinQA. Answer fields (`qa.answer`, `qa.exe_ans`, `qa.program`, `qa.gold_inds` and other annotations or retrieval outputs) never enter model prompts or router features. Test labels stay sealed until the held-out study.

Source: Chen et al., *FinQA: A Dataset of Numerical Reasoning over Financial Data* (EMNLP 2021), https://github.com/czyssrs/FinQA. The licence is in `data/FINQA_LICENSE.txt`.
