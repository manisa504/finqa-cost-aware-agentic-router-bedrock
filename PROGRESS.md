# Session handoff
Active milestone 00 | Spec ready for review | Implementation pending
Packaging checks ran on the eight examples. No full splits, live AWS calls or trained models are included.
First prompt: Read CLAUDE.md. Review spec 00 against this folder, run the existing offline checks and present the acceptance plan. Stop before edits.
For every milestone append date, status, acceptance IDs, commands and outcomes, artifact paths, decisions, blockers and next prompt.

## 2026-12-19 | Step 0 cleanup + SPEC 00 review | Done, BUILD 00 pending
Cleanup: deleted IMG_3618.zip (byte-identical to AgentRoute_Claude_Code.zip), Manisha_AgentRoute_AWS_Starter_Package.zip (strict subset, files verified identical with cmp) and the root blueprint .docx (identical to docs/ copy). Flattened AgentRoute_AWS/ into the root. Original package kept intact at _archive/AgentRoute_Claude_Code.zip. FinQA-main.zip (upstream commit 0f16e28, full splits) moved untouched to data/raw/ for milestone 01. Both git-ignored.
Environment: default python3 is 3.10.13 (violates 3.11+). Created .venv with uv on Python 3.12.13, stdlib only. Local git repo initialized, no remote.
Baseline (.venv/bin/python): scripts/inspect_data.py → exit 0, preview only, 8 records, median 14.5 question words, median 24 table cells. unittest discover → 1 test, OK.
Preview SHA-256: 5ce57466dbae380f61532480cc85873619b26ccb3cd5368c7059c190bbc45abe
Spec 00: clarifications 1–10 and acceptance matrix added, status Accepted. Acceptance IDs 00-A..00-E all unimplemented.
Blockers: none. No network, AWS or paid calls made.
Next prompt: I accept spec 00. BUILD 00 only. Run the tests, demonstrate the outputs, update PROGRESS.md and stop.
