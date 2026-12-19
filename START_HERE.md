# Start here
The project is set up in this folder: `.venv` (Python 3.12), a local git repo, and the full FinQA data in `data/finqa/`. Open Claude Code here and paste one prompt at a time. The current state is at the top of PROGRESS.md.

## Prompts
| When | Prompt |
|---|---|
| New session or after a reset | `Read CLAUDE.md and PROGRESS.md. Give me status and the next step in 3 lines.` |
| Start a milestone | `SPEC NN only.` |
| Approve it | `Accept spec NN. BUILD NN only.` |
| Check it | `REVIEW NN.` |
| Fix review gaps | `Fix the REVIEW NN gaps only.` |
| Answer a decision | `Decision N: option B.` |

Milestones are listed in specs/ROADMAP.md. Each one runs SPEC, then BUILD, then REVIEW. Milestones that call paid AWS services (03 and later) stop and ask for scope and a cost ceiling first.
