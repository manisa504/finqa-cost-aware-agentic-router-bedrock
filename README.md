<h1 align="center">
  <a href="https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
      <img src="docs/assets/logo-light.svg" alt="AgentRoute" width="420">
    </picture>
  </a>
</h1>

<p align="center">
  <i align="center">A cost-aware agentic router for financial question answering on Amazon Bedrock: send every question to the cheapest model likely to get it right</i>
</p>

<h4 align="center">
  <a href="https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/">
    <img src="https://img.shields.io/badge/project%20site-live-3b82f6.svg?style=flat-square" alt="project site" style="height: 20px;">
  </a>
  <a href="docs/media/agentroute-explainer.mp4">
    <img src="https://img.shields.io/badge/explainer-74%20seconds-d95652.svg?style=flat-square&logo=youtube&logoColor=white" alt="explainer video" style="height: 20px;">
  </a>
  <a href="docs/MODEL_CARD.md">
    <img src="https://img.shields.io/badge/model%20card-read-yellow.svg?style=flat-square" alt="model card" style="height: 20px;">
  </a>
  <br>
  <a href="https://aws.amazon.com/bedrock/">
    <img src="https://img.shields.io/badge/Amazon%20Bedrock-Nova%20Micro%20·%20Lite%20·%20Pro-ff9900.svg?style=flat-square&logo=amazonwebservices&logoColor=white" alt="Amazon Bedrock" style="height: 20px;">
  </a>
  <a href="infra/template.json">
    <img src="https://img.shields.io/badge/AWS%20SAM-serverless-7289da.svg?style=flat-square" alt="AWS SAM" style="height: 20px;">
  </a>
  <a href="https://www.python.org/">
    <img src="https://img.shields.io/badge/python-3.11%2B-3776ab.svg?style=flat-square&logo=python&logoColor=white" alt="python" style="height: 20px;">
  </a>
  <a href="tests/">
    <img src="https://img.shields.io/badge/tests-offline%2C%20no%20paid%20calls-22c55e.svg?style=flat-square" alt="tests" style="height: 20px;">
  </a>
</h4>

<p align="center">
  <a href="https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/">
    <img src="docs/media/readme/hero.png" alt="AgentRoute project site"/>
  </a>
</p>

<p align="center">
  <b><a href="https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/">Project site</a></b> ·
  <b><a href="docs/media/agentroute-explainer.mp4">74-second explainer video</a></b> ·
  <b><a href="docs/MODEL_CARD.md">Model card</a></b> ·
  <b><a href="runs/06/report.md">Held-out report</a></b>
</p>

## Introduction

`AgentRoute` answers numerical questions about company financial reports (FinQA) and decides, **before each call**,
which Amazon Bedrock model should answer.

Calibrated predictors estimate each model's chance of getting the question right from the question, table and text
alone. A policy then picks **the cheapest model likely to be right** within the budget and deadline, and a label-free
validator checks the answer.

The project covers the whole path: a leakage-safe data pipeline, live data collection on three Nova models, learned
routing, a sealed held-out evaluation, and a serverless AWS deployment that was tested live and torn down clean.

Built end to end by **Manisha Shah**, Senior Data Scientist / ML Engineer.

<details open>
<summary>
 Highlights
</summary> <br />

<p align="center">
    <img width="49%" src="docs/media/readme/why.png" alt="Why route: most questions don't need the premium model"/>
&nbsp;
    <img width="49%" src="docs/media/readme/walkthrough.png" alt="How one request is routed, in eight steps"/>
</p>

<p align="center">
    <img width="49%" src="docs/media/readme/results.png" alt="Results on a sealed test set"/>
&nbsp;
    <img width="49%" src="docs/media/readme/rigor.png" alt="Engineering practices"/>
</p>

<p align="center">
  <a href="https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/#film">
    <img width="80%" src="docs/media/explainer-poster.png" alt="AgentRoute explainer video, 74 seconds"/>
  </a>
  <br><sub>▶ Watch the 74-second explainer on the project site.</sub>
</p>

</details>

## Why route at all

On the 477 held-out questions, Nova Pro costs **about 11 times as much per correct answer** as Nova Lite. Most
questions do not need it: a cheaper Nova model answered **276 of 360** questions that any model solved.

<p align="center">
    <img width="49%" src="docs/charts/01-cheapest-correct-model.svg" alt="Cheapest Nova model that answered each held-out question correctly"/>
&nbsp;
    <img width="49%" src="docs/charts/02-cost-per-correct.svg" alt="Cost per correct answer by model, router and hindsight-best routing"/>
</p>

If a router could see that in advance, it would keep Pro's quality at a fraction of its cost. AgentRoute measures
how much of that saving a router can capture when it may use only what is known before the call.

## What was built

| | |
|---|---|
| **Data pipeline** | About 2,000 FinQA questions, prepared so that reference answers can never leak into prompts or router features. Splits are grouped by company-year so that no company-year appears in two splits (train 1,000 / validation 500 / held-out 500). The grader has frozen unit rules. |
| **Live data collection** | Every question was run on three Bedrock models (Nova Micro, Lite and Pro), with budget reservations, a crash-safe journal and resume without rebilling. |
| **Learned routing** | Per-model success predictors (logistic and boosted trees, grouped cross-validation, Platt calibration), a label-free answer validator, and 32 routing policies compared on validation, then frozen. |
| **Serverless deployment** | An authenticated async API, Lambda, Step Functions, a DynamoDB budget ledger with conditional writes, private S3 and CloudWatch alarms. It passed smoke, security, failure-injection and rollback tests, then was torn down clean. |
| **Handoff** | A Streamlit dashboard, a static summary, a three-minute demo, a model card, a runbook, seven architecture diagrams and a 74-second narrated explainer video. |

## How it works

Only what is known **before the call** is used. Labels, reasoning programs, retrieval ranks and post-call telemetry
never enter the router.

1. **Load:** the request is parsed with exact keys and size limits. Financial text is treated as data, never executed.
2. **Claim:** a conditional DynamoDB write claims the task, so a duplicate event exits without calling a model.
3. **Features:** statistics of the question, table and text.
4. **Predict:** each model's calibrated probability of answering correctly.
5. **Decide:** the frozen policy, learned(0.75), sends the question to the cheapest model whose estimate is at least
   0.75, otherwise to Pro, and skips any model that cannot meet the deadline or budget.
6. **Reserve:** the worst-case cost is reserved in the ledger before the call.
7. **Call and validate:** Bedrock Converse at temperature 0; the validator checks schema, unit cue and one-step
   arithmetic support, and marks doubtful answers low-confidence or abstains.
8. **Settle:** the unused reservation is refunded and the result is written once.

![Routing decision](docs/architecture/03-routing-decision.png)

## Results on a sealed 477-question test set

> [!IMPORTANT]
> The router was frozen before the held-out set was unsealed, and nothing was tuned on it.

- **Quality held:** the frozen router matched Nova Pro's accuracy within 0.21 pp (replayed on identical responses).
- **A 79% savings ceiling:** a cheaper Nova model answered 276 of 360 solvable questions correctly. Routing each
  question to the cheapest correct model would cut cost per correct answer by 79% versus always using Pro. This is a
  hindsight upper bound (descriptive only; never used to tune the router).
- **Key finding: difficulty prediction is the lever.** Routing from the question alone captured 2.1% lower cost per
  correct answer (95% CI 0.9% to 3.5%). Pre-call difficulty signals are weak, so the router kept 463 of 477 live
  requests on Pro (14 to Lite) to protect quality. Stronger pre-call features and wider price tiers (for example Nova
  vs Claude vs Fable) are what turn the 79% ceiling into realised savings.

| Measure | Router vs always-Pro |
|---|---|
| Cost per correct answer (replayed) | **2.1% lower** (95% CI 0.9% to 3.5%) |
| Accuracy difference (replayed) | **−0.21 pp** (95% CI −0.65 to 0.00) |
| p95 latency (measured live, end to end) | **3,044 ms** vs **840 ms** for a single Pro call |
| Held-out accuracy by model | Micro **0.289** · Lite **0.541** · Pro **0.673** (matrix, grader) |
| Estimated Bedrock spend, every experiment | about **$2.66** at list price; billing reconciliation is pending |

<p align="center">
    <img width="49%" src="docs/charts/03-accuracy.svg" alt="Accuracy by model and router"/>
&nbsp;
    <img width="49%" src="docs/charts/04-savings-ceiling.svg" alt="Savings ceiling versus savings captured"/>
</p>

<p align="center">
    <img width="49%" src="docs/charts/05-live-routing.svg" alt="Where the live router sent requests"/>
&nbsp;
    <img width="49%" src="docs/charts/06-live-latency.svg" alt="Live latency distribution"/>
</p>

> [!NOTE]
> The live p95 includes a slow group of requests consistent with one retry backoff. The live run did not log
> attempts, so the cause is unconfirmed; attempt logging was added afterwards.

The predictors beat the base rate only narrowly (Brier score), which is why the policy rarely trusted a cheaper
model. Reliability plots: [models/04/](models/04/). Every chart is computed from committed run files by
[docs/charts/make_charts.py](docs/charts/make_charts.py), and a test regenerates them to prove it.

## Architecture

Drawn in draw.io with the official AWS Architecture Icons. Sources: [docs/architecture/](docs/architecture/)
(`.drawio`; each PNG also embeds its diagram, so it opens for editing in draw.io). Regenerate with
`scripts/render_diagrams.sh`.

<details open>
<summary>
 1. End-to-end system
</summary> <br />

The local ML pipeline collects labels from Amazon Bedrock, trains and freezes the router, and deploys it as a
serverless stack.

![End-to-end system](docs/architecture/01-system-overview.png)
</details>

<details open>
<summary>
 2. Serverless request path
</summary> <br />

An IAM-authenticated async API: submit returns 202, a Step Functions Standard workflow routes the task, and the
client polls for status.

![Serverless request path](docs/architecture/02-serverless-request-path.png)
</details>

<details>
<summary>
 3. Budget ledger and idempotency
</summary> <br />

DynamoDB conditional writes handle duplicate submissions, duplicate events and concurrent budget races.

![Budget ledger and idempotency](docs/architecture/04-budget-ledger-idempotency.png)
</details>

<details>
<summary>
 4. Security and observability
</summary> <br />

Least-privilege roles, a private TLS-only bucket, redacted logs and three CloudWatch alarms.

![Security and observability](docs/architecture/05-security-observability.png)
</details>

<details>
<summary>
 5. Deploy, verify and tear down
</summary> <br />

An AWS SAM deployment, five live checks, and a teardown that scans for leftover resources.

![Deploy, verify and tear down](docs/architecture/06-deploy-verify-teardown.png)
</details>

<details>
<summary>
 6. Data collection and billing reconciliation
</summary> <br />

Every Bedrock call is reserved, journaled and costed; billed usage is reconciled separately from the estimates.

![Data collection and billing reconciliation](docs/architecture/07-data-collection-billing.png)
</details>

The routing decision inside the Route Lambda is shown under [How it works](#how-it-works).

## Engineering practices

- **No leakage by construction:** prompts and router features are built from an allowlist of fields, and a sentinel
  test proves that answer fields cannot reach them.
- **One look at the test set:** the held-out split stayed sealed until the frozen policy unsealed it once
  (policies/heldout_seal.json). All model outcomes for a question stay in one split.
- **Money is reserved before it is spent:** every paid call reserves its worst case first, stops on an unknown price,
  and resumes from a journal without paying twice. Estimated cost and billed cost are kept separate.
- **Every number is reproducible:** run files are committed, outputs rebuild byte for byte, and the docs, dashboard,
  charts, site and video read their numbers from the same data layer, with tests that fail if prose and data disagree.
- **Production habits in staging:** IAM-only API access, least-privilege roles, a private bucket, redacted logs,
  alarms, a tested rollback, and a teardown that measures leftovers. Promotion is gated in code
  (deploy.check_promotion).

## Usage

The quickest way to explore AgentRoute is the [project site](https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/):
it has the explainer video, an interactive walkthrough of one routing decision, the results and every architecture
diagram. Nothing needs to be installed.

<details>
<summary>
  Deeper reading
</summary> <br />

- [Model card](docs/MODEL_CARD.md): intended use, measurements, limitations and the savings ceiling.
- [Held-out report](runs/06/report.md): the sealed evaluation, with confidence intervals.
- [Reproduce guide](docs/REPRODUCE.md): every step from raw data to the final numbers.
- [Runbook](docs/RUNBOOK.md): deploy, verify, roll back and tear down.
- [Progress log](PROGRESS.md): a dated record of every milestone, with commands and results.
</details>

## Development

<details open>
<summary>
Pre-requisites
</summary> <br />

- Python 3.11 or newer (`.venv` is 3.12)
- [uv](https://github.com/astral-sh/uv) for installing the requirements
- Optional: the draw.io CLI (diagrams), plus Google Chrome and ffmpeg for the explainer video. Narration uses
  ElevenLabs text-to-speech when `ELEVENLABS_API_KEY` is set, otherwise the macOS `say` voice
</details>

<details open>
<summary>
Running AgentRoute
</summary> <br />

> [!NOTE]
> Nothing in the test suite calls AWS or pays for a model call. The demo and dashboard run from recorded runs.

1. Install the requirements:
```bash
uv pip install --python .venv/bin/python -r requirements.txt -r requirements-dashboard.txt
```

2. Run the offline test suite:
```bash
.venv/bin/python -m unittest discover -s tests
```

3. Run the three-minute demo from recorded runs:
```bash
.venv/bin/python -m src.agentroute.demo
```

4. Open the dashboard locally, or build its static outputs (dashboard.json and summary.html):
```bash
.venv/bin/streamlit run app/dashboard.py
.venv/bin/python -m src.agentroute.dashboard_data --out runs/08
```

5. Regenerate the charts, diagrams, video and project site:
```bash
.venv/bin/python docs/charts/make_charts.py     # README and site charts
scripts/render_diagrams.sh                      # architecture diagrams (draw.io CLI)
.venv/bin/python docs/video/make_video.py       # explainer video (Chrome, ffmpeg; ElevenLabs if ELEVENLABS_API_KEY is set)
.venv/bin/python docs/site/build_site.py        # project site (docs/index.html)
```

6. Check that a fresh copy rebuilds everything:
```bash
scripts/fresh_check.sh
```
</details>

<details>
<summary>
Repository layout
</summary> <br />

| Path | Purpose |
|---|---|
| `specs/` | Roadmap and one accepted spec per milestone (00–08) |
| `PROGRESS.md` | Status and a dated log of every milestone, with commands and results |
| `src/agentroute/` | Library: data, grader, bench, features, train, validator, policy, replay, study, AWS handlers, deploy, dashboard |
| `tests/` | Offline unittest suite |
| `runs/` | Committed run records (attempts, tasks, reports, AWS evidence). Response text stays local |
| `policies/`, `models/04/` | Frozen policy, held-out seal, predictor metrics and calibration |
| `infra/template.json` | SAM template (staging only) |
| `app/dashboard.py` | Streamlit dashboard |
| `docs/` | Project site, model card, reproduce guide, runbook, architecture diagrams, charts, video |
</details>

## Future work

- **Wider price tiers:** add Claude and Fable models next to Nova. Claude access on Bedrock is pending for this account.
- **Stronger pre-call features:** better difficulty signals from the question, the table and the document, so the
  router can confidently send easy questions to cheaper models.
- **Validator-driven escalation:** try a cheap model first and escalate when the validator flags its answer.

## Resources

- **[Project site](https://manisa504.github.io/finqa-cost-aware-agentic-router-bedrock/)** for the interactive overview and video.
- **[Explainer video](docs/media/agentroute-explainer.mp4)** for the 74-second narrated walkthrough.
- **[Model card](docs/MODEL_CARD.md)** for measurements, limitations and intended use.
- **[Held-out report](runs/06/report.md)** for the sealed evaluation.
- **[Reproduce guide](docs/REPRODUCE.md)** and **[Runbook](docs/RUNBOOK.md)** for rebuilding and operating the stack.
- **[Progress log](PROGRESS.md)** for the milestone history.

## Data and licence

FinQA supplies the questions, report context and reference answers. The Bedrock measurements (tokens, latency,
correctness, cost) were produced by this project. Answer fields (`qa.answer`, `qa.exe_ans`, `qa.program`,
`qa.gold_inds`) never enter prompts or router features. The held-out split was sealed until the frozen policy
unsealed it once (policies/heldout_seal.json).

Source: Chen et al., *FinQA: A Dataset of Numerical Reasoning over Financial Data* (EMNLP 2021),
https://github.com/czyssrs/FinQA. The licence is in `data/FINQA_LICENSE.txt`. Geist fonts on the project site are
under the SIL Open Font License ([docs/assets/FONTS-LICENSE.md](docs/assets/FONTS-LICENSE.md)).
