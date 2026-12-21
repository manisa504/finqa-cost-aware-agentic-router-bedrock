#!/usr/bin/env bash
# Regenerate the draw.io architecture diagrams and export PNGs (diagram XML embedded, so each PNG opens in draw.io).
# Needs the draw.io desktop app (CLI: drawio). Offline; no AWS calls.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-.venv/bin/python}
DRAWIO=${DRAWIO:-drawio}
"$PY" docs/architecture/generate_diagrams.py
for f in docs/architecture/*.drawio; do
  "$DRAWIO" --export --format png --embed-diagram --scale 2 --border 16 --output "${f%.drawio}.png" "$f" 2>/dev/null | grep -- '->' || true
done
