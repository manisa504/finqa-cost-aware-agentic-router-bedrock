# Manisha Shah | AgentRoute
Extract to a fresh directory. Open a terminal in AgentRoute_AWS beside CLAUDE.md. Run claude. Paste one prompt at a time.

1. Read CLAUDE.md and PROGRESS.md. Review specs/00-offline.md against the files, run the existing offline checks and show the acceptance plan. Stop before edits.
2. I accept spec 00. BUILD 00 only. Run the tests, demonstrate the outputs, update PROGRESS.md and stop.
3. REVIEW 00. Check each acceptance ID against actual files and test results. Report gaps without edits.
4. If gaps remain, fix only those gaps and repeat review. Otherwise use this prompt: SPEC 01 only. Inspect the downloader and draft the full data audit spec. Stop before implementation.
5. Repeat BUILD and REVIEW for each accepted milestone in specs/ROADMAP.md. After a session reset ask Claude to read CLAUDE.md and PROGRESS.md and summarize the next unfinished acceptance ID.

If using the existing folder instead, copy CLAUDE.md, PROGRESS.md, START_HERE.md, specs/ and tests/test_starter.py alongside the extracted README.md. Merge existing instruction files manually. Keep the original ZIP intact.
