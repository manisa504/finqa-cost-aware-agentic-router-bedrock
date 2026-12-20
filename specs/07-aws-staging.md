# 07 | AWS staging and operations | Accepted

## User outcome and decision supported
- A reviewer can submit a financial question to an authenticated, asynchronous AWS API and poll for the routed answer. They can see that budget, idempotency, timeouts, alarms, rollback and teardown work on real AWS.
- Decision supported: is the router operable as a service, and is promotion correctly blocked?
- 06 failed (G1 cost, G3 latency), so this milestone deploys to **staging only**. Promotion to any other stage must refuse.

## Dependencies and evidence from previous phase
- Frozen policy: policies/05/policy.json, sha f8ee9cbf, learned(0.75), policy 05.1, validator v1, features f1.
- Artifact 04.2 in build/04/04.2. Its manifest sha must match the policy; the joblib files are git-ignored.
- Router: src/agentroute/route.py (Router, Ledger, Store), with backoff, deadline and fail-closed on uncertain calls. Provider: providers_bedrock.BedrockProvider.
- Gates: runs/06/gates.json, verdict **failed**. Seal: policies/heldout_seal.json.
- AWS: account …1790 has no alias (an SCP denies list-account-aliases). us-east-2, profile research. Nova Micro/Lite/Pro `us.` inference profiles work. Claude is still blocked.
- Local tooling: SAM CLI and cfn-lint are not installed. Docker is installed but not running. Predictor dependencies are about 150 MB unzipped (scikit-learn 39 MB, scipy 81 MB, numpy 26 MB, plus joblib).

## In scope / excluded
In scope:
- A SAM template with these parts:
  - HTTP API with IAM (SigV4) auth: POST /tasks, GET /tasks/{id};
  - Submit, Status and Route Lambdas (Python 3.12, arm64);
  - Step Functions Standard;
  - DynamoDB tables for tasks/claims and the budget ledger (conditional writes);
  - a private S3 bucket;
  - CloudWatch log groups (7-day retention) and alarms.
- DynamoDB-backed Ledger and Store that keep the route.py interfaces.
- A packaging script, a promotion gate and a deploy/teardown wrapper.
- One staging deployment in the approved sandbox. Smoke, security, timeout, alarm and rollback checks. Same-day teardown.

Excluded:
- Any production stage. Promotion is blocked by 06.
- Changing the policy, predictor, validator, prompt or thresholds (no retuning).
- Held-out requests: smoke tests use validation requests only.
- Claude; Cognito/user pools; custom domains; VPC; KMS customer-managed keys; multi-region.
- SageMaker (04 phase L stays deferred). Dashboards (08).

## Inputs and outputs
- **infra/template.json** (SAM, JSON so stdlib tests can inspect it):
  - Parameters: Stage (allowed: `staging`), BudgetUsd (default 0.50), DeadlineMs (default 30000).
  - Every resource is tagged `project=agentroute`, `stage=staging`.
- **POST /tasks**, body ≤ 64 KiB:
  - Exact keys: `{"request_id": str ≤ 128 [A-Za-z0-9/._-], "question", "pre_text", "table", "post_text"}`.
  - Unknown keys, including any label field (`answer`, `exe_ans`, `program`, `gold_inds`), give **400**. Labels never reach the router.
  - Returns **202** `{"request_id", "task_key", "status": "queued"}`, where task_key = sha256(request_id) in hex. FinQA IDs contain `/`, which path parameters cannot carry.
  - A repeat with an identical body returns 202 with the current status. The same id with a different body returns **409**.
- **GET /tasks/{task_key}** returns **200** with:
  `{"request_id", "status": queued|running|answered|abstained|budget|deadline|uncertain|failed, "answer_text"?, "final_model"?, "calls", "cost_usd", "low_confidence", "policy_sha256"}`.
  An unknown id gives **404**. Unsigned or foreign-account calls give **403** (API Gateway).
- **Storage:**
  - S3 `requests/{sha256(request_id)}.json` and `results/…`. Block Public Access on, SSE-S3, TLS-only bucket policy, 7-day lifecycle.
  - Tasks table (pk request_id) holds the status, the claim and a body hash.
  - Budget table (pk `ledger`) holds funds in integer micro-USD. Reserve is a conditional update with `funds >= amount`; settle refunds the difference.
- **Logs** are JSON lines with request_id hash, model, attempt, tokens, est. cost, latency, status and error type. They **never** hold question, table, text or answer content.
- **Package:** build/07/route.zip from pinned manylinux_2_28 aarch64 wheels (Lambda python3.12 runs on Amazon Linux 2023; numpy 2.5.5 ships no manylinux2014 aarch64 wheel) plus the 04.2 artifact and policy.json. A manifest records the sha of each file.
- **Evidence:** runs/07-aws/ with stack outputs (account masked), smoke results, check transcripts and teardown proof. Kept separate from local test output.

## Design
- **Flow:**
  1. Submit validates and projects the input with schema.project_request, then stores the request in S3.
  2. It writes the task with a conditional put, then starts the Step Functions execution, named `sha256(request_id)[:64]`. AWS deduplicates executions by name.
  3. Route runs Router(policy, BedrockProvider, DynamoLedger, DynamoStore, …) and writes the result.
  4. Status reads the result.
- Step Functions: a task timeout of DeadlineMs + 15 s. Retries only on Lambda service errors; the Router does model retries. Catch sets the status to `failed`.
- **Promotion gate:** `python -m src.agentroute.deploy` refuses any stage except `staging` unless runs/06/gates.json says `pass` and its policy sha equals the seal. The template also allows only `staging`.
- **Alarms:**
  - Step Functions ExecutionsFailed ≥ 1;
  - Route Lambda Errors ≥ 1;
  - Budget remaining < 20%, as an EMF metric from Route.

  No SNS email: alarm states are checked through the API.
- **Fault injection** (for testing the alarm and failure path): a template parameter, off by default, lets Route raise when request_id starts with `fault-`. It is on only during the 07-L5 check.
- **Alternative considered:** a Lambda container image on ECR, which has no size limit. It needs Docker and ECR, adding cost and steps. A zip (about 150 MB unzipped, uploaded via S3) fits Lambda's 250 MB limit, so zip it is.

## Risks, failure handling, cost ceiling and rollback
- **IAM/SCP:** the org SCP may deny iam:CreateRole or other actions. Preflight uses read-only calls only. A failed create rolls back automatically and the failure is recorded; no workaround around an SCP.
- **Package parity:** arm64 wheels may differ from macOS. 07-F (offline) and 07-L3 (live) compare predicted probabilities to the local artifact (|Δ| ≤ 1e-9).
- **Uncertain calls:** Route fails closed (status `uncertain`). A retry never runs automatically.
- **Cost:**
  - Bedrock smoke ≤ 10 validation requests. The budget table is capped at $0.50.
  - Infrastructure for under 24 h: Lambda, Step Functions, DynamoDB on-demand, S3, API calls and 3 alarms ≈ $0.05.
  - Ceiling: **$2 total**. No CMK, NAT, ECR or provisioned capacity.
  - An AWS Budgets alert is optional (alerts are not caps).
- **Rollback:**
  - CloudFormation rolls back failed updates automatically, and 07-L6 proves it.
  - Teardown: `sam delete`, then empty and delete the bucket and delete the log groups. A tag query must show zero `project=agentroute` resources.
  - If teardown fails, list what is left and stop.
- **Security:**
  - Least-privilege roles per function. No wildcard actions except Bedrock InvokeModel, scoped to the three inference profiles and their foundation-model ARNs.
  - No secrets in the repo. Account IDs are masked in evidence.

## Acceptance matrix
| ID | Given | When | Then (measurable) | Test / command | Evidence path |
|---|---|---|---|---|---|
| 07-A | infra/template.json | structural checks | IAM auth on every route; SFN type STANDARD; bucket blocks public access, is encrypted and TLS-only; log retention 7 days; no `*` actions except scoped Bedrock; every resource tagged; Stage allows only `staging`; `sam validate --lint` passes | test_deploy::test_template (offline) + `sam validate --lint` | tests, PROGRESS.md |
| 07-B | submit/status handlers with stubbed AWS clients | valid, oversize, unknown or label keys, bad id, duplicate same/different body, unknown id | 202 / 400 / 400 / 400 / 202 same / 409 / 404; one execution per id | test_aws_handlers (botocore Stubber, offline) | tests |
| 07-C | DynamoLedger and DynamoStore (stubbed) | reserve beyond funds, settle, concurrent claim, release after crash | ConditionalCheckFailed → refused, no overspend; settle refunds; second claim waits or returns done; release frees | test_aws_store (offline) | tests |
| 07-D | Route handler with fake provider and stubbed tables | answered, deadline, budget, uncertain, crash | status matches route.Router; uncertain is never retried; crash → `failed` via Catch path; log lines hold no question, table or answer text (sentinel test) | test_aws_handlers::test_route (offline) | tests |
| 07-E | gates.json failed or passed, seal match or mismatch | deploy wrapper with stage staging or prod | staging allowed; prod refused unless pass and sha matches seal; the dry run lists the stack, parameters, tags and template resources, and makes no AWS calls (a CloudFormation change set would need AWS calls) | test_deploy::test_promotion_gate (offline) | tests |
| 07-F | packaging script | build | zip ≤ 250 MB unzipped; pinned versions match requirements.txt (minus awscrt) and are tested; manifest shas; predictor parity on local fixtures with the packaged artifact (|Δp| ≤ 1e-9) | test_deploy::test_package (offline) | build/07/manifest.json |
| 07-G | regression | full suite | all earlier tests pass on 3.12 and 3.11 | unittest discover | PROGRESS.md |
| 07-L1 | approval naming account …1790, us-east-2, the Nova IDs, the $2 ceiling | preflight (read-only) + package + dry run (the prebuilt zip is deployed; no `sam build`) | identity and region confirmed; plan listed; no resources yet | deploy --dry-run | runs/07-aws/preflight.json |
| 07-L2 | approved | deploy staging | stack CREATE_COMPLETE; outputs recorded (masked) | deploy --stage staging | runs/07-aws/stack.json |
| 07-L3 | deployed | submit/status for ≤ 10 validation requests (signed) | all reach a terminal status; graded locally afterwards; deployed vs local predictor |Δp| ≤ 1e-9; costs logged | smoke script | runs/07-aws/smoke.json |
| 07-L4 | deployed | unsigned request; GetPublicAccessBlock; Logs Insights for a sentinel question string | 403; all four blocks true; 0 matches | security check script | runs/07-aws/security.json |
| 07-L5 | deployed | request with a 200 ms deadline (policy p95s are 581–678 ms); a `fault-` request with injection on | status `deadline`; execution failed → status `failed`; ExecutionsFailed and Errors alarms reach ALARM; injection then turned off | ops check script | runs/07-aws/ops.json |
| 07-L6 | deployed | an update that must fail (invalid parameter) | UPDATE_ROLLBACK_COMPLETE; a follow-up smoke request still answers | rollback check | runs/07-aws/rollback.json |
| 07-L7 | all checks done | teardown | stack deleted; bucket and log groups gone; tag query returns 0 resources | deploy --teardown | runs/07-aws/teardown.json |
| 07-L8 | ≥ 24 h after teardown | billing check (Cost Explorer, ≈ $0.01) | billed cost per service recorded, separate from estimates | Cost Explorer | PROGRESS.md |

## Ordered tasks
1. Install SAM CLI and cfn-lint into a separate tool venv (.tools/, git-ignored, pinned versions). Local only.
2. Tests 07-A to 07-F first (red). Then template.json, aws_store.py (DynamoLedger, DynamoStore), aws_handlers.py (submit, status, route), deploy.py (gate, package, dry run, deploy, teardown), and docs/07-aws.md (runbook: deploy, check, rollback, teardown).
3. Full suite, then commit.
4. With approval: preflight and dry run, then 07-L2 to 07-L7 in one session. Teardown the same day.
5. Stop for review. 07-L8 at least 24 h later.

## Decisions (at most 3, one line each: question | options | recommendation)
1. API auth | IAM SigV4 / Cognito user pool | **IAM SigV4**: no user pool to run or tear down; testable with signed CLI calls; Cognito adds cost and steps for no study value.
2. Lambda packaging | zip of pinned arm64 wheels (~150 MB) / container image on ECR | **zip**: no Docker or ECR, fits the 250 MB limit, and parity is tested offline and live.
3. What to deploy, given 06 failed | frozen learned(0.75) to staging with promotion blocked / Pro-only baseline | **frozen policy, staging only**: no retuning, and it shows the promotion gate refusing a failed policy.

## Change log
- 2026-12-20: drafted.
- 2026-12-20: accepted with decisions 1-3 as recommended (IAM SigV4; zip package; frozen policy, staging only). Status is looked up by task_key = sha256(request_id), because IDs contain '/'.
- 2026-12-20 (BUILD): optional deadline_ms in a submission (100–30,000 ms). The route Lambda has a direct-invoke parity mode (predictor only, no model call) for 07-L3. RouteMemoryMb parameter lets 07-L6 force a failed update. Wheels target manylinux_2_28 aarch64; library test folders are left out of the zip (214 MB of 250 MiB).
- 2026-12-20 (REVIEW 07 fixes): 07-E and 07-L1 wording now matches the build (resource plan, not a change set; prebuilt zip, no `sam build`). Teardown evidence is measured per resource type, including IAM roles. Ops reads FaultInjection back from the stack.
