# AWS starting checklist

1. Use a development AWS account or approved sandbox; configure a least-privilege IAM role and AWS CLI credentials using your organization's approved method. Do not store secrets in this repository.
2. Confirm the selected AWS Region supports your intended Bedrock models. Review pricing for each exact model/version and configure an AWS Budgets alert (alerts are not hard spending caps).
3. Retrieve the complete dataset and run the local inspection script. Use private S3 storage with block public access and encryption enabled.
4. Set `BUCKET` to the name of an existing private project bucket and run:

```bash
aws s3 cp data/finqa/ "s3://${BUCKET}/agentroute/raw/finqa/" --recursive --exclude '*' --include '*.json'
```

5. Keep train, dev, test and evaluation artifacts separately controlled. Only expose approved context and questions to models. Do not expose answer/program labels to the router at inference time.
6. Use a SageMaker AI notebook or local Python environment for EDA. Pilot 10–20 requests per Bedrock model and reconcile usage/pricing before approving the full benchmark budget. Record model identifiers, versions, region, prompt version, timestamp, input/output tokens, error status, latency and estimated cost. Account for retries and escalation in total task cost.
7. Follow the blueprint for baseline comparisons, supervised router training, calibration, held-out evaluation, deployment and monitoring.

No AWS resources have been provisioned by this bundle. Review costs and clean up unused resources after experiments.
