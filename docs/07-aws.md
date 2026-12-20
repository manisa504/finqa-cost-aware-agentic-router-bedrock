# 07 AWS staging: runbook

The staging stack is an authenticated, asynchronous version of the router. It runs the frozen 05 policy
(learned(0.75), sha f8ee9cbf) with the 04.2 predictor. **Only `staging` deploys.** The 06 held-out verdict
is *failed*, and `deploy` refuses any other stage until a passed verdict exists for the sealed policy.

```
client --SigV4--> HTTP API (IAM auth) --> Submit Lambda --> S3 requests/ + DynamoDB task (conditional) --> Step Functions
                                     \--> Status Lambda <-- DynamoDB task/result <-- Route Lambda (Router + Bedrock Nova)
                                                                                        | DynamoDB ledger (conditional)
CloudWatch: 7-day logs (ids, models, tokens and costs only) and alarms: Route errors, executions failed, budget < 20%.
```

## API
- `POST /tasks` with exactly `request_id, question, pre_text, table, post_text`, plus an optional `deadline_ms`
  (100 to 30,000).
  - A label or unknown key gives 400. The same id with the same body gives 202 for the same task. The same id
    with a different body gives 409.
  - Returns `task_key` = sha256(request_id).
- `GET /tasks/{task_key}` returns the status: queued, running, answered, abstained, budget, deadline, uncertain
  or failed. When there is a result, it also returns the answer, the models called and the estimated cost.

## Commands (Python 3.12 venv; SAM CLI in .tools/)
1. Package (local, no AWS): `.venv/bin/python -m src.agentroute.deploy package`.
   It builds build/07/route.zip from pinned manylinux_2_28 aarch64 wheels, the frozen policy, the 04.2 artifact
   and the price snapshot.
2. Dry run, which makes no AWS calls: `... deploy plan --stage staging --profile research --region us-east-2 --ceiling-usd 2`.
3. Preflight, read-only: `.venv/bin/python -m src.agentroute.aws_checks preflight --profile research --region us-east-2`.
4. With approval, deploy: `... deploy deploy --stage staging --profile research --region us-east-2 --ceiling-usd 2`.
5. Checks. Evidence goes to runs/07-aws/:
   - `aws_checks smoke` (10 validation requests, plus predictor parity);
   - `aws_checks security`;
   - `aws_checks ops` (deadline, then fault injection on and off, then alarms);
   - `aws_checks rollback`.
6. Teardown, the same day: `... deploy teardown --profile research --region us-east-2`.
   It empties the bucket and deletes the stack, then requires that zero `project=agentroute` resources remain.

## Rollback
- CloudFormation rolls back any failed create or update; 07-L6 proves this with an invalid memory size.
- To return to a known state, redeploy from the last good commit. To remove everything, run teardown.
- Uncertain model calls are never retried automatically: the task stays `uncertain`.

## Cost
The Bedrock ledger is capped by BudgetUsd (default $0.50, at most $1). Infrastructure for under a day costs about
$0.05. There is no CMK, NAT, ECR or provisioned capacity. Estimates are kept separate from billing; billing is
checked at least 24 h after teardown (07-L8).
