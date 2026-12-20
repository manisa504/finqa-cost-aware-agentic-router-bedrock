#!/usr/bin/env bash
# 08-H: verify AgentRoute from a fresh copy of the committed tree. Offline except PyPI; no AWS or model calls.
# Clones HEAD into a temp dir, installs the pinned packages into a new Python 3.12 venv, runs the full suite
# (real-data tests skip: raw FinQA is not in Git), rebuilds the dashboard data and compares it with the
# committed runs/08/dashboard.json byte for byte. Writes runs/08/fresh_check.txt.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
OUT="$ROOT/runs/08/fresh_check.txt"
trap 'rm -rf "$WORK"' EXIT
mkdir -p "$ROOT/runs/08"
{
  echo "fresh check $(date '+%Y-%m-%dT%H:%M:%S%z')"
  git -C "$ROOT" log --oneline -1 | sed 's/^/HEAD: /'
  git clone -q "$ROOT" "$WORK/repo"
  cd "$WORK/repo"
  uv venv -q .venv --python 3.12
  uv pip install -q --python .venv/bin/python -r requirements.txt -r requirements-dashboard.txt
  echo "python: $(.venv/bin/python --version)"
  .venv/bin/python -m unittest discover -s tests -v > suite.txt 2>&1 || { tail -30 suite.txt; echo "SUITE FAILED"; exit 1; }
  grep -E '^Ran |^OK' suite.txt
  echo "skipped tests:"; grep -E "skipped '" suite.txt | sed -E "s/^(test_[a-z_]+) .*skipped '(.*)'/  \1: \2/" || true
  if grep -q "skipped 'streamlit" suite.txt; then echo "APP SMOKE SKIPPED (streamlit missing)"; exit 1; fi
  echo "app smoke (08-F): ran"
  .venv/bin/python -m src.agentroute.dashboard_data --out "$WORK/out" > /dev/null
  if cmp -s "$WORK/out/dashboard.json" runs/08/dashboard.json; then echo "dashboard.json: byte-identical to committed"
  else echo "dashboard.json: DIFFERS from committed"; exit 1; fi
  .venv/bin/python -m src.agentroute.demo --no-local > /dev/null && echo "demo (no local files): ran"
  echo "RESULT: PASS"
} 2>&1 | tee "$OUT"
grep -q "RESULT: PASS" "$OUT"
