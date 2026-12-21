# Runbook: deploy, check, roll back, tear down

The full AWS walkthrough is in [07-aws.md](07-aws.md). Every step that calls AWS needs approval naming the
account, region, model IDs and cost ceiling.

## State today
- The staging stack is **torn down**. Teardown confirmed that no stacks, roles, tables, buckets, functions, state
  machines, alarms, APIs or log groups remain (runs/07-aws/teardown.json).
- Production is **gated**: `deploy` refuses any stage except `staging` unless every check in runs/06/gates.json passes and the policy matches the held-out seal.

## Deploy staging
```bash
.venv/bin/python -m src.agentroute.deploy package
.venv/bin/python -m src.agentroute.deploy plan   --stage staging --profile research --region us-east-2 --ceiling-usd 2
.venv/bin/python -m src.agentroute.deploy deploy --stage staging --profile research --region us-east-2 --ceiling-usd 2
```

## Check
`python -m src.agentroute.aws_checks smoke|security|ops|rollback --profile research --region us-east-2`.
Evidence goes to runs/07-aws/.

## Roll back
- **A failed create or update:** CloudFormation rolls back automatically (proven in runs/07-aws/rollback.json).
- **A bad release:** check out the last good commit, run `deploy package`, then `deploy deploy`.
- **Uncertain model calls** are never retried automatically. The task stays `uncertain`. Check billing before
  re-submitting it under a new request_id.
- **Budget:** the Bedrock ledger (BudgetUsd, at most $1) refuses calls once spent. Raising it means redeploying
  with a new ledger table; the existing ledger is never refilled.

## Tear down
```bash
.venv/bin/python -m src.agentroute.deploy teardown --profile research --region us-east-2
```
- Teardown empties the data bucket and deletes the stack. It also deletes the SAM deploy bucket if 07 created it.
- It then measures leftovers per resource type, and exits 4 if anything remains.

## Alarms
| Alarm | Meaning | First action |
|---|---|---|
| RouteErrors ≥ 1 | the Route Lambda raised | read the Route log group (ids only), then the Step Functions execution |
| ExecutionsFailed ≥ 1 | a task ended `failed` | same as above; the task is already marked failed |
| BudgetRemainingFraction < 0.2 | the ledger is nearly spent | stop submitting; reconcile spend |
