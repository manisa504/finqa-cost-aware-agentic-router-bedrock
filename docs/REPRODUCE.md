# Reproduce AgentRoute

## 1. Fresh copy check (offline, about 5 minutes, $0)
```bash
scripts/fresh_check.sh            # clone → venv → pinned install → suite → dashboard data → app smoke
```
- The check writes runs/08/fresh_check.txt.
- Raw FinQA is not in Git, so 4 real-data tests skip; the check says so.
- Every reported number is recomputed from the committed run files in runs/, models/04 and policies/.

## 2. Rebuild from raw data (optional, offline)
```bash
.venv/bin/python scripts/download_finqa.py      # network; takes no flags; downloads into data/finqa and rewrites its manifest
git diff data/finqa/manifest.json               # sha256 must equal the committed ones; then: git checkout -- data/finqa/manifest.json
.venv/bin/python -m src.agentroute.audit --data data/finqa --out data/splits --seed 20261219        # 01 splits (byte-identical)
.venv/bin/python -m src.agentroute.exclusions --data data/finqa --splits data/splits/split_manifest.json --out data/grading
.venv/bin/python -m src.agentroute.train --outcomes runs/03-dev-train/tasks.jsonl --out build/04/04.2   # 04 predictors
.venv/bin/python -m src.agentroute.selection --artifact build/04/04.2 --out policies/05                 # 05 selection
```
With raw data present, the four skipped tests run. Rebuilding the selection reproduces policies/05/policy.json
byte for byte (sha256 f8ee9cbf5676).

## 3. Replay and report the held-out study (offline; needs the local responses)
```bash
.venv/bin/python -m src.agentroute.study replay --artifact build/04/04.2 --matrix runs/06-heldout-matrix --out runs/06
.venv/bin/python -m src.agentroute.study report --matrix runs/06-heldout-matrix --replay runs/06/replay.json \
    --live-dir runs/06-heldout-live --out runs/06
```

## 4. Paid steps (need explicit approval: account, region, model IDs, ceiling)
| Step | Command | Recorded cost (estimated) |
|---|---|---|
| 03 development matrix | `bench --provider bedrock --split train|validation ...` | $1.62 |
| 06 held-out matrix and live | `bench --split heldout --unseal-heldout ...`; `study live ...` | $0.98 |
| 07 staging stack | `deploy deploy ...`; `aws_checks smoke|security|ops|rollback`; `deploy teardown` | ≈ $0.01 Bedrock plus a few cents of infrastructure |

The held-out split is sealed to policy f8ee9cbf (policies/heldout_seal.json). Any other policy is refused.

## Environment
- Python 3.12 (`.venv`, uv). The suite also passes on 3.11.
- Pins: requirements.txt (core), requirements-lambda.txt (Lambda, arm64), requirements-dashboard.txt (Streamlit).
- AWS: profile `research`, us-east-2, Bedrock Converse through `us.` inference profiles.
