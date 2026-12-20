"""07 live checks against the deployed staging stack. Each writes evidence to runs/07-aws/<check>.json.

    python -m src.agentroute.aws_checks preflight --profile research --region us-east-2      (read-only)
    python -m src.agentroute.aws_checks smoke     --profile research --region us-east-2 --n 10
    python -m src.agentroute.aws_checks security  --profile research --region us-east-2
    python -m src.agentroute.aws_checks ops       --profile research --region us-east-2      (two stack updates)
    python -m src.agentroute.aws_checks rollback  --profile research --region us-east-2      (one failing update)

Smoke requests come from the validation split only (held-out stays sealed). Labels stay local: answers are graded
after the API returns. Account IDs are masked and credentials are never printed.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from .deploy import ROOT, STACK, DeployError, deploy_stack

EVIDENCE = ROOT / 'runs' / '07-aws'
TERMINAL = ('answered', 'abstained', 'budget', 'deadline', 'uncertain', 'failed')
NOVA = ('us.amazon.nova-micro-v1:0', 'us.amazon.nova-lite-v1:0', 'us.amazon.nova-pro-v1:0')


def mask(text):
    return re.sub(r'\b\d{8}(\d{4})\b', r'…\1', text)


def write_evidence(name, doc):
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    path = EVIDENCE / f'{name}.json'
    path.write_text(mask(json.dumps(doc, indent=2, sort_keys=True, default=str)) + '\n', encoding='utf-8')
    return path


def smoke_requests(data_dir, splits, exclusions, n, tag):
    """First n validation requests (sorted ids, grader exclusions removed) as API submissions plus local labels."""
    from .exclusions import load_split_context
    from .schema import project_request
    _, manifest, by_id = load_split_context(data_dir, splits)
    excluded = json.loads(Path(exclusions).read_text())['excluded']
    out = []
    for task_id in sorted(manifest['splits']['validation']):
        if task_id in excluded:
            continue
        rec = by_id[task_id]
        req = project_request(rec)
        sub = {'request_id': f'{tag}-{task_id}', **{k: req[k] for k in ('question', 'pre_text', 'table', 'post_text')}}
        out.append((sub, rec['qa']))
        if len(out) == n:
            break
    return out


class Api:
    """SigV4-signed calls to the HTTP API (execute-api). Never logs headers."""

    def __init__(self, session, url, region):
        self.session, self.url, self.region = session, url.rstrip('/'), region

    def call(self, method, path, body=None, signed=True):
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest
        data = json.dumps(body).encode('utf-8') if body is not None else None
        headers = {'content-type': 'application/json'} if data else {}
        req = AWSRequest(method=method, url=self.url + path, data=data, headers=headers)
        if signed:
            SigV4Auth(self.session.get_credentials().get_frozen_credentials(), 'execute-api', self.region).add_auth(req)
        http = urllib.request.Request(self.url + path, data=data, headers=dict(req.headers.items()), method=method)
        try:
            with urllib.request.urlopen(http, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b'{}')
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            try:
                return exc.code, json.loads(raw or b'{}')
            except ValueError:
                return exc.code, {'raw': raw[:200].decode('utf-8', 'replace')}

    def run(self, submission, timeout_s=150):
        code, body = self.call('POST', '/tasks', submission)
        if code != 202:
            return {'submit_code': code, 'body': body}
        key, started = body['task_key'], time.monotonic()
        while time.monotonic() - started < timeout_s:
            code, status = self.call('GET', f'/tasks/{key}')
            if code == 200 and status['status'] in TERMINAL:
                status['wall_s'] = round(time.monotonic() - started, 2)
                return status
            time.sleep(2)
        return {'task_key': key, 'status': 'timeout_waiting'}


def _outputs(session):
    stack = session.client('cloudformation').describe_stacks(StackName=STACK)['Stacks'][0]
    return stack, {o['OutputKey']: o['OutputValue'] for o in stack.get('Outputs', [])}


def preflight(session, region):
    ident = session.client('sts').get_caller_identity()
    bedrock = session.client('bedrock')
    profiles = {}
    for m in NOVA:
        try:
            profiles[m] = bedrock.get_inference_profile(inferenceProfileIdentifier=m)['status']
        except Exception as exc:  # noqa: BLE001
            profiles[m] = type(exc).__name__
    cfn = session.client('cloudformation')
    stacks = {}
    for name in (STACK, 'aws-sam-cli-managed-default'):
        try:
            stacks[name] = cfn.describe_stacks(StackName=name)['Stacks'][0]['StackStatus']
        except Exception:  # noqa: BLE001 - absent
            stacks[name] = 'absent'
    return {'account': ident['Account'], 'arn_role': ident['Arn'].split('/')[1] if '/' in ident['Arn'] else 'n/a',
            'region': region, 'inference_profiles': profiles, 'stacks': stacks,
            'checked_at': time.strftime('%Y-%m-%dT%H:%M:%S%z')}


def smoke(session, region, args):
    from .grader import AmbiguousLabel, grade, make_gold
    from .selection import load_predictor
    _, out = _outputs(session)
    api = Api(session, out['ApiUrl'], region)
    rows = []
    reqs = smoke_requests(args.data, args.splits, args.exclusions, args.n, args.tag)
    for sub, qa in reqs:
        status = api.run(sub)
        try:
            g = grade(make_gold(qa['answer'], qa['exe_ans']), status.get('answer_text')) \
                if status.get('status') == 'answered' else None
        except AmbiguousLabel:
            g = None
        rows.append({'request_id': sub['request_id'], 'status': status.get('status'),
                     'final_model': status.get('final_model'), 'calls': status.get('calls'),
                     'cost_usd': status.get('cost_usd'), 'wall_s': status.get('wall_s'),
                     'correct': bool(g and g.correct)})
    lam = session.client('lambda')
    resp = lam.invoke(FunctionName=out['RouteFunction'],
                      Payload=json.dumps({'parity_requests': [s for s, _ in reqs]}).encode())
    deployed = json.loads(resp['Payload'].read())
    local, _, _ = load_predictor(args.artifact)
    deltas = []
    for (sub, _), probs in zip(reqs, deployed.get('probabilities', [])):
        loc = local({'id': 'parity', **{k: sub[k] for k in ('question', 'pre_text', 'table', 'post_text')}})
        deltas.append(max(abs(loc[m] - probs[m]) for m in loc))
    return {'requests': rows, 'terminal': sum(r['status'] in TERMINAL for r in rows), 'n': len(rows),
            'correct': sum(r['correct'] for r in rows),
            'est_cost_usd': format(sum(float(r['cost_usd'] or 0) for r in rows), '.6f'),
            'parity_max_abs_delta': max(deltas) if deltas else None,
            'parity_ok': bool(deltas) and len(deltas) == len(reqs) and max(deltas) <= 1e-9,
            'deployed_policy_sha256': deployed.get('policy_sha256'), 'function_error': resp.get('FunctionError'),
            'pass': all(r['status'] in TERMINAL for r in rows) and bool(deltas) and len(deltas) == len(reqs)
            and max(deltas) <= 1e-9}


def security(session, region, args):
    _, out = _outputs(session)
    api = Api(session, out['ApiUrl'], region)
    probe = smoke_requests(args.data, args.splits, args.exclusions, 1, args.tag)[0][0]
    unsigned_post, _ = api.call('POST', '/tasks', probe, signed=False)
    unsigned_get, _ = api.call('GET', '/tasks/' + '0' * 64, signed=False)
    pab = session.client('s3').get_public_access_block(Bucket=out['DataBucket'])['PublicAccessBlockConfiguration']
    logs = session.client('logs')
    sentinel = probe['question'][:40].replace('"', '')
    groups = [f'/aws/lambda/agentroute-staging-{n}' for n in ('submit', 'status', 'route')]
    q = logs.start_query(logGroupNames=groups, startTime=int(time.time()) - 86400, endTime=int(time.time()),
                         queryString=f'fields @message | filter @message like "{sentinel}" | limit 5')
    for _ in range(30):
        res = logs.get_query_results(queryId=q['queryId'])
        if res['status'] in ('Complete', 'Failed', 'Cancelled'):
            break
        time.sleep(2)
    return {'unsigned_post': unsigned_post, 'unsigned_get': unsigned_get, 'public_access_block': pab,
            'log_query_status': res['status'], 'log_matches_for_question_text': len(res.get('results', [])),
            'pass': unsigned_post == 403 and unsigned_get == 403 and all(pab.values())
            and res['status'] == 'Complete' and not res.get('results')}


def _alarm_states(session, names):
    cw = session.client('cloudwatch')
    return {a['AlarmName']: a['StateValue'] for a in cw.describe_alarms(AlarmNames=names)['MetricAlarms']}


def _deploy(args, **overrides):
    ns = argparse.Namespace(stage='staging', profile=args.profile, region=args.region, budget_usd=args.budget_usd,
                            deadline_ms=30_000, fault_injection='off', route_memory_mb=1536)
    for k, v in overrides.items():
        setattr(ns, k, v)
    deploy_stack(ns)


def ops(session, region, args):
    _, out = _outputs(session)
    api = Api(session, out['ApiUrl'], region)
    sub = smoke_requests(args.data, args.splits, args.exclusions, 1, f'{args.tag}-deadline')[0][0]
    deadline = api.run({**sub, 'deadline_ms': 200})
    _deploy(args, fault_injection='on')
    try:
        fault = api.run({**sub, 'request_id': f'fault-{args.tag}-1'})
        names = out['Alarms'].split(',')
        wanted = [n for n in names if 'ExecutionsFailed' in n or 'RouteErrors' in n]
        states, started = {}, time.monotonic()
        while time.monotonic() - started < 420:
            states = _alarm_states(session, wanted)
            if states and all(v == 'ALARM' for v in states.values()):
                break
            time.sleep(20)
    finally:
        _deploy(args, fault_injection='off')
    stack, _ = _outputs(session)
    after = {p['ParameterKey']: p['ParameterValue'] for p in stack['Parameters']}.get('FaultInjection')
    return {'deadline_status': deadline.get('status'), 'fault_status': fault.get('status'), 'alarm_states': states,
            'fault_injection_after': after,  # read back from the stack, not assumed
            'pass': deadline.get('status') == 'deadline' and fault.get('status') == 'failed' and after == 'off'
            and bool(states) and all(v == 'ALARM' for v in states.values())}


def rollback(session, region, args):
    import subprocess
    failed = False
    try:
        _deploy(args, route_memory_mb=20000)  # above Lambda's 10,240 MB: the update must fail and roll back
    except subprocess.CalledProcessError:
        failed = True
    status = 'unknown'
    for _ in range(60):
        stack, out = _outputs(session)
        status = stack['StackStatus']
        if not status.endswith('IN_PROGRESS'):
            break
        time.sleep(10)
    api = Api(session, out['ApiUrl'], region)
    sub = smoke_requests(args.data, args.splits, args.exclusions, 1, f'{args.tag}-after-rollback')[0][0]
    after = api.run(sub)
    return {'update_failed': failed, 'stack_status': status, 'request_after': after.get('status'),
            'pass': failed and status == 'UPDATE_ROLLBACK_COMPLETE' and after.get('status') in ('answered', 'abstained')}


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.aws_checks', description=__doc__.splitlines()[0])
    parser.add_argument('check', choices=('preflight', 'smoke', 'security', 'ops', 'rollback'))
    parser.add_argument('--profile', required=True)
    parser.add_argument('--region', required=True)
    parser.add_argument('--n', type=int, default=10)
    parser.add_argument('--tag', default='s07')
    parser.add_argument('--budget-usd', default='0.50')
    parser.add_argument('--data', type=Path, default=ROOT / 'data' / 'finqa')
    parser.add_argument('--splits', type=Path, default=ROOT / 'data' / 'splits' / 'split_manifest.json')
    parser.add_argument('--exclusions', type=Path, default=ROOT / 'data' / 'grading' / 'grader_exclusions.json')
    parser.add_argument('--artifact', type=Path, default=ROOT / 'build' / '04' / '04.2')
    args = parser.parse_args(argv)
    if args.region != 'us-east-2':
        print('the approved region is us-east-2', file=sys.stderr)
        return 1
    if not 1 <= args.n <= 10:
        print('--n must be 1 to 10 (spec 07 smoke cap)', file=sys.stderr)
        return 1
    import boto3
    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    try:
        if args.check == 'preflight':
            doc = preflight(session, args.region)
        else:
            doc = {'smoke': smoke, 'security': security, 'ops': ops, 'rollback': rollback}[args.check](
                session, args.region, args)
    except DeployError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    path = write_evidence(args.check, doc)
    print(mask(json.dumps({k: v for k, v in doc.items() if k != 'requests'}, default=str))[:1500])
    print(f'wrote {path.relative_to(ROOT)}')
    return 0 if doc.get('pass', True) is not False else 5


if __name__ == '__main__':
    sys.exit(main())
