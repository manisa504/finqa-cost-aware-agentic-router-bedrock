"""07: Lambda handlers. submit (POST /tasks), status (GET /tasks/{task_key}), route (Step Functions task).

- submit validates an exact-key request (labels or unknown keys -> 400), stores it in private S3, records the task
  with a conditional put (same id + same body -> same task; other body -> 409) and starts one execution per task_key.
- route loads the frozen policy and the 04.2 predictor once per container and runs route.Router with the
  DynamoDB ledger and store. It returns only {task_key, status}: no text enters Step Functions history.
- Logs are JSON lines built from an allowlist: ids are hashed, no question, table, text or answer content.
"""
import base64
import hashlib
import json
import os
import re
import time
from dataclasses import dataclass, field
from decimal import Decimal

from botocore.exceptions import ClientError

from .aws_store import DynamoLedger, DynamoStore, _conditional_failed
from .route import Router

MAX_BODY_BYTES = 64 * 1024
ID_RE = re.compile(r'[A-Za-z0-9/._-]{1,128}')
KEY_RE = re.compile(r'[0-9a-f]{64}')
REQUIRED = ('request_id', 'question', 'pre_text', 'table', 'post_text')
OPTIONAL = ('deadline_ms',)
MIN_DEADLINE_MS, MAX_DEADLINE_MS = 100, 30_000
LOG_KEYS = ('event', 'task_key', 'status', 'final_model', 'calls', 'cost_usd', 'low_confidence', 'skipped',
            'latency_ms', 'model_id', 'attempt', 'error_type', 'input_tokens', 'output_tokens', 'est_usd',
            'wall_latency_ms', 'provider_latency_ms', 'error')


class BadRequest(ValueError):
    pass


def task_key(request_id):
    return hashlib.sha256(request_id.encode('utf-8')).hexdigest()


def log(record):
    """One JSON line from allowlisted keys only (never content)."""
    print(json.dumps({k: record[k] for k in LOG_KEYS if k in record}, sort_keys=True, default=str))


def _reply(code, body):
    return {'statusCode': code, 'headers': {'content-type': 'application/json'}, 'body': json.dumps(body)}


def _no_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise BadRequest(f'duplicate key: {key[:40]}')
        out[key] = value
    return out


def _no_constants(name):
    raise BadRequest('NaN and Infinity are not allowed')


def _str_list(value, name):
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise BadRequest(f'{name} must be a list of strings')


def parse_submission(raw):
    if len(raw) > MAX_BODY_BYTES:
        raise BadRequest('body too large')
    try:
        doc = json.loads(raw.decode('utf-8'), object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
    except (UnicodeDecodeError, ValueError) as exc:
        raise BadRequest(str(exc) if isinstance(exc, BadRequest) else 'body is not valid JSON') from None
    if not isinstance(doc, dict):
        raise BadRequest('body must be a JSON object')
    keys = set(doc)
    if not set(REQUIRED) <= keys or not keys <= set(REQUIRED + OPTIONAL):
        raise BadRequest(f'keys must be {", ".join(REQUIRED)} (optional: deadline_ms)')
    if not isinstance(doc['request_id'], str) or not ID_RE.fullmatch(doc['request_id']):
        raise BadRequest('request_id: 1-128 of A-Z a-z 0-9 / . _ -')
    if not isinstance(doc['question'], str) or not doc['question'].strip():
        raise BadRequest('question must be a non-empty string')
    _str_list(doc['pre_text'], 'pre_text')
    _str_list(doc['post_text'], 'post_text')
    if not isinstance(doc['table'], list) or not doc['table']:
        raise BadRequest('table must be a non-empty list of rows')
    for row in doc['table']:
        _str_list(row, 'table rows')
    if 'deadline_ms' in doc:
        d = doc['deadline_ms']
        if isinstance(d, bool) or not isinstance(d, int) or not MIN_DEADLINE_MS <= d <= MAX_DEADLINE_MS:
            raise BadRequest(f'deadline_ms must be an integer from {MIN_DEADLINE_MS} to {MAX_DEADLINE_MS}')
    return doc


def body_sha(doc):
    return hashlib.sha256(json.dumps(doc, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


@dataclass
class Clients:
    ddb: object
    s3: object
    sfn: object
    tasks_table: str
    ledger_table: str
    bucket: str
    state_machine_arn: str
    policy_sha256: str

    @classmethod
    def from_env(cls):
        import boto3
        return cls(ddb=boto3.client('dynamodb'), s3=boto3.client('s3'), sfn=boto3.client('stepfunctions'),
                   tasks_table=os.environ['TASKS_TABLE'], ledger_table=os.environ['LEDGER_TABLE'],
                   bucket=os.environ['DATA_BUCKET'], state_machine_arn=os.environ.get('STATE_MACHINE_ARN', ''),
                   policy_sha256=os.environ.get('POLICY_SHA256', ''))


_CLIENTS = None


def _clients(clients):
    global _CLIENTS
    if clients is not None:
        return clients
    if _CLIENTS is None:
        _CLIENTS = Clients.from_env()
    return _CLIENTS


def _get_task(c, key):
    return c.ddb.get_item(TableName=c.tasks_table, Key={'tkey': {'S': key}}, ConsistentRead=True).get('Item')


def submit(event, context=None, clients=None):
    c = _clients(clients)
    raw = event.get('body') or ''
    try:
        raw = base64.b64decode(raw, validate=True) if event.get('isBase64Encoded') else raw.encode('utf-8')
        doc = parse_submission(raw)
    except (BadRequest, ValueError) as exc:
        return _reply(400, {'error': str(exc)[:200]})
    key, sha = task_key(doc['request_id']), body_sha(doc)
    try:
        c.ddb.put_item(TableName=c.tasks_table,
                       Item={'tkey': {'S': key}, 'request_id': {'S': doc['request_id']}, 'body_sha': {'S': sha},
                             'task_status': {'S': 'queued'}, 'created': {'N': str(int(time.time()))}},
                       ConditionExpression='attribute_not_exists(tkey)')
    except ClientError as exc:
        if not _conditional_failed(exc):
            raise
        item = _get_task(c, key) or {}
        if item.get('body_sha', {}).get('S') != sha:
            return _reply(409, {'error': 'request_id already used with a different body', 'task_key': key})
        state = item.get('task_status', {}).get('S', 'queued')
        if state != 'queued':
            return _reply(202, {'request_id': doc['request_id'], 'task_key': key, 'status': state})
    # first submit, or a retry of one that may have stopped before starting its execution
    c.s3.put_object(Bucket=c.bucket, Key=f'requests/{key}.json', Body=json.dumps(doc, sort_keys=True).encode('utf-8'))
    try:
        c.sfn.start_execution(stateMachineArn=c.state_machine_arn, name=key, input=json.dumps({'task_key': key}))
    except ClientError as exc:
        if exc.response.get('Error', {}).get('Code') != 'ExecutionAlreadyExists':
            raise
    log({'event': 'submit', 'task_key': key, 'status': 'queued'})
    return _reply(202, {'request_id': doc['request_id'], 'task_key': key, 'status': 'queued'})


def status(event, context=None, clients=None):
    c = _clients(clients)
    key = (event.get('pathParameters') or {}).get('task_key', '')
    item = _get_task(c, key) if KEY_RE.fullmatch(key or '') else None
    if not item:
        return _reply(404, {'error': 'unknown task'})
    out = {'request_id': item['request_id']['S'], 'task_key': key, 'status': item['task_status']['S'],
           'policy_sha256': c.policy_sha256}
    if 'result_json' in item:
        res = json.loads(item['result_json']['S'])
        out.update({k: res.get(k) for k in ('answer_text', 'final_model', 'calls', 'cost_usd', 'low_confidence')})
        out['status'] = res['status']
    return _reply(200, out)


# ---------- route ----------

@dataclass
class Runtime:
    policy: object
    policy_sha256: str
    predictor: object
    prices: dict
    p95_ms: dict
    max_tokens: int
    provider: object
    budget_usd: Decimal
    deadline_ms: int
    extra: dict = field(default_factory=dict)

    @classmethod
    def from_bundle(cls, root=None):
        """Frozen policy, 04.2 predictor (hash and parity checked) and prices packaged under bundle/."""
        import boto3
        from .policy import Policy, load_frozen
        from .pricing import load_prices
        from .providers_bedrock import BedrockProvider, client_config
        from .selection import load_predictor
        root = (root or os.path.join(os.environ.get('LAMBDA_TASK_ROOT', '.'), 'bundle'))
        doc = load_frozen(os.path.join(root, 'policy.json'))
        manifest = os.path.join(root, 'artifact', 'manifest.json')
        with open(manifest, 'rb') as fh:
            if hashlib.sha256(fh.read()).hexdigest() != doc['artifact']['manifest_sha256']:
                raise RuntimeError('packaged artifact does not match the frozen policy')
        predictor, _, _ = load_predictor(os.path.join(root, 'artifact'))
        prices = load_prices(os.path.join(root, 'prices.json'), live=True)
        region = os.environ['AWS_REGION']
        max_tokens = doc['executor']['max_tokens']
        provider = BedrockProvider(boto3.client('bedrock-runtime', region_name=region, config=client_config()),
                                   region=region, max_tokens=max_tokens)
        return cls(policy=Policy.from_params(doc['params']), policy_sha256=doc['sha256'], predictor=predictor,
                   prices=prices['models'], p95_ms=doc['executor']['p95_latency_ms'], max_tokens=max_tokens,
                   provider=provider, budget_usd=Decimal(os.environ['BUDGET_USD']),
                   deadline_ms=int(os.environ.get('DEADLINE_MS', MAX_DEADLINE_MS)))


class _LoggedProvider:
    """Logs every attempt (model, attempt, error, tokens, latency, est. cost); never the prompt or the text."""

    def __init__(self, inner, prices, key):
        self.inner, self.prices, self.key = inner, prices, key
        self.name = getattr(inner, 'name', 'unknown')

    def invoke(self, model_id, prompt, *, task_id, attempt):
        from .bench import _attempt_cost
        response = self.inner.invoke(model_id, prompt, task_id=task_id, attempt=attempt)
        cost = _attempt_cost(response, self.prices[model_id])
        log({'event': 'attempt', 'task_key': self.key, 'model_id': model_id, 'attempt': attempt,
             'error_type': response.error_type, 'input_tokens': response.input_tokens,
             'output_tokens': response.output_tokens, 'wall_latency_ms': response.wall_latency_ms,
             'provider_latency_ms': response.latency_ms, 'est_usd': format(cost, 'f') if cost is not None else None})
        return response


_RUNTIME = None


def route(event, context=None, clients=None, runtime=None, fault_injection=None):
    global _RUNTIME
    c = _clients(clients)
    if runtime is None:
        if _RUNTIME is None:
            _RUNTIME = Runtime.from_bundle()
        runtime = _RUNTIME
    if fault_injection is None:
        fault_injection = os.environ.get('FAULT_INJECTION') == 'on'
    if 'parity_requests' in event:  # direct invoke only (07-L3): predictor output, no model call, no table writes
        reqs = event['parity_requests']
        if not isinstance(reqs, list) or len(reqs) > 20:
            raise ValueError('parity_requests: a list of at most 20 requests')
        probabilities = []
        for r in reqs:
            doc = parse_submission(json.dumps({**r, 'request_id': 'parity'}).encode('utf-8'))  # same rules as submit
            probabilities.append(runtime.predictor({'id': 'parity', **{k: doc[k] for k in REQUIRED[1:]}}))
        return {'policy_sha256': runtime.policy_sha256, 'probabilities': probabilities}
    key = event['task_key']
    if not KEY_RE.fullmatch(key):
        raise ValueError('bad task_key')
    item = _get_task(c, key)
    if not item:
        raise ValueError('unknown task')
    if fault_injection and item['request_id']['S'].startswith('fault-'):
        raise RuntimeError('injected fault (07-L5)')  # Step Functions Catch marks the task failed
    doc = json.loads(c.s3.get_object(Bucket=c.bucket, Key=f'requests/{key}.json')['Body'].read())
    request = {'id': doc['request_id'], **{k: doc[k] for k in ('question', 'pre_text', 'table', 'post_text')}}
    deadline = min(int(doc.get('deadline_ms', runtime.deadline_ms)), runtime.deadline_ms)
    try:
        c.ddb.update_item(TableName=c.tasks_table, Key={'tkey': {'S': key}}, UpdateExpression='SET task_status = :s',
                          ConditionExpression='attribute_not_exists(result_json)',
                          ExpressionAttributeValues={':s': {'S': 'running'}})
    except ClientError as exc:
        if not _conditional_failed(exc):
            raise
    ledger = DynamoLedger(c.ddb, c.ledger_table, runtime.budget_usd)
    ledger.ensure()
    store = DynamoStore(c.ddb, c.tasks_table)
    router = Router(runtime.policy, _LoggedProvider(runtime.provider, runtime.prices, key), ledger, store,
                    runtime.prices, runtime.p95_ms, runtime.predictor, max_tokens=runtime.max_tokens)
    started = time.monotonic()
    result = router.answer(key, request, deadline)
    c.s3.put_object(Bucket=c.bucket, Key=f'results/{key}.json', Body=json.dumps(result, sort_keys=True).encode('utf-8'))
    log({'event': 'routed', 'task_key': key, 'status': result['status'], 'final_model': result.get('final_model'),
         'calls': result.get('calls'), 'cost_usd': result.get('cost_usd'), 'low_confidence': result.get('low_confidence'),
         'skipped': result.get('skipped'), 'latency_ms': round((time.monotonic() - started) * 1000, 1)})
    print(json.dumps({'_aws': {'Timestamp': int(time.time() * 1000), 'CloudWatchMetrics': [{
        'Namespace': 'AgentRoute', 'Dimensions': [[]],
        'Metrics': [{'Name': 'BudgetRemainingFraction', 'Unit': 'None'}]}]},
        'BudgetRemainingFraction': ledger.fraction_remaining()}))
    return {'task_key': key, 'status': result['status']}
