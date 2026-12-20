"""07: promotion gate, Lambda package, dry run, deploy and teardown of the staging stack.

    python -m src.agentroute.deploy plan     --stage staging --profile research --region us-east-2 --ceiling-usd 2
    python -m src.agentroute.deploy package  [--site build/07/site]          (downloads pinned arm64 wheels via uv)
    python -m src.agentroute.deploy deploy   --stage staging --profile research --region us-east-2 --ceiling-usd 2
    python -m src.agentroute.deploy teardown --profile research --region us-east-2

Only `staging` deploys while runs/06/gates.json says the frozen policy failed (spec 07, ROADMAP "block promotion").
plan makes no AWS calls. deploy and teardown are live: run them only with approval naming account, region,
model IDs and the cost ceiling.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / 'infra' / 'template.json'
STACK = 'agentroute-staging'
LAMBDA_UNZIPPED_LIMIT = 262_144_000  # 250 MiB, code plus layers
DEFAULTS = {'policy': ROOT / 'policies' / '05' / 'policy.json', 'artifact': ROOT / 'build' / '04' / '04.2',
            'prices': ROOT / 'data' / 'pricing' / 'bedrock_us-east-2_2026-12-19_v2.json',
            'requirements': ROOT / 'requirements-lambda.txt', 'gates': ROOT / 'runs' / '06' / 'gates.json',
            'seal': ROOT / 'policies' / 'heldout_seal.json', 'out': ROOT / 'build' / '07',
            'tools': ROOT / '.tools' / 'bin'}
TAGS = {'project': 'agentroute', 'stage': 'staging'}


class DeployError(Exception):
    pass


# ---------- promotion gate (07-E) ----------

def check_promotion(stage, gates_path, seal_path):
    """staging is always allowed; any other stage needs a passed 06 verdict for the sealed policy."""
    if stage == 'staging':
        return
    gates = json.loads(Path(gates_path).read_text(encoding='utf-8'))
    if gates.get('verdict') != 'pass':
        raise DeployError(f'promotion blocked: the 06 held-out verdict is {gates.get("verdict")!r}, not pass '
                          f'(failed gates: {gates.get("failed")}); only stage staging may deploy')
    seal = json.loads(Path(seal_path).read_text(encoding='utf-8'))
    if (gates.get('policy') or {}).get('sha256') != seal.get('policy_sha256'):
        raise DeployError('promotion blocked: the passed policy is not the one in the held-out seal')


# ---------- package (07-F) ----------

def read_requirements(path):
    reqs = {}
    for line in Path(path).read_text(encoding='utf-8').splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            name, version = line.split('==')
            reqs[re.sub(r'\[.*\]', '', name).strip()] = version.strip()
    return reqs


def dist_name(name):
    return re.sub(r'[-_.]+', '_', name).lower()


def _installed(site):
    found = {}
    for dist in Path(site).glob('*.dist-info'):
        name, _, version = dist.name[:-len('.dist-info')].rpartition('-')
        found[dist_name(name)] = version
    return found


def install_wheels(site, requirements):
    """Pinned manylinux_2_28 aarch64 wheels for Python 3.12 (Lambda python3.12 runs on Amazon Linux 2023,
    glibc 2.34), no dependency resolution: the pins are the contract."""
    if Path(site).exists():
        shutil.rmtree(site)
    cmd = ['uv', 'pip', 'install', '--python', sys.executable, '--no-deps', '--only-binary', ':all:',
           '--python-version', '3.12', '--python-platform', 'aarch64-manylinux_2_28', '--target', str(site),
           '-r', str(requirements)]
    subprocess.run(cmd, check=True)


def _add(zf, files, arcname, data):
    info = zipfile.ZipInfo(arcname, date_time=(2026, 1, 1, 0, 0, 0))
    info.external_attr = 0o644 << 16
    info.compress_type = zipfile.ZIP_DEFLATED
    zf.writestr(info, data)
    files[arcname] = hashlib.sha256(data).hexdigest()
    return len(data)


def build_bundle(out_dir, site, policy, artifact, prices, requirements):
    """route.zip = site packages + src/agentroute + bundle/{policy.json, prices.json, artifact/}; manifest.json."""
    reqs = read_requirements(requirements)
    installed = _installed(site)
    wrong = {n: installed.get(dist_name(n)) for n, v in reqs.items() if installed.get(dist_name(n)) != v}
    if wrong:
        raise DeployError(f'site packages do not match the pinned versions: {wrong}')
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files, total = {}, 0
    tmp = out_dir / 'route.zip.tmp'
    with zipfile.ZipFile(tmp, 'w') as zf:
        for path in sorted(Path(site).rglob('*')):
            rel = path.relative_to(site).as_posix()
            # library test suites (scipy, sklearn, numpy `tests/` folders, ~98 MB) are never imported at runtime
            if path.is_file() and '__pycache__' not in rel and not rel.endswith('.pyc') \
                    and 'tests' not in path.relative_to(site).parts[:-1]:
                total += _add(zf, files, rel, path.read_bytes())
        src = ROOT / 'src'
        for path in sorted(src.rglob('*.py')):
            if '__pycache__' not in path.parts:
                total += _add(zf, files, path.relative_to(ROOT).as_posix(), path.read_bytes())
        total += _add(zf, files, 'bundle/policy.json', Path(policy).read_bytes())
        total += _add(zf, files, 'bundle/prices.json', Path(prices).read_bytes())
        for path in sorted(Path(artifact).iterdir()):
            if path.is_file():
                total += _add(zf, files, f'bundle/artifact/{path.name}', path.read_bytes())
    if total > LAMBDA_UNZIPPED_LIMIT:
        tmp.unlink()
        raise DeployError(f'package is {total:,} bytes unzipped; Lambda allows {LAMBDA_UNZIPPED_LIMIT:,}')
    os.replace(tmp, out_dir / 'route.zip')
    manifest = {'packages': reqs, 'unzipped_bytes': total, 'files': files,
                'zip_sha256': hashlib.sha256((out_dir / 'route.zip').read_bytes()).hexdigest(),
                'platform': 'manylinux_2_28_aarch64 / cp312'}
    (out_dir / 'manifest.json').write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    return manifest


# ---------- plan / deploy / teardown ----------

def _params(args):
    return {'Stage': args.stage, 'BudgetUsd': args.budget_usd, 'DeadlineMs': str(args.deadline_ms),
            'FaultInjection': args.fault_injection, 'RouteMemoryMb': str(getattr(args, 'route_memory_mb', 1536))}


def plan_text(args):
    t = json.loads(TEMPLATE.read_text(encoding='utf-8'))
    lines = ['DRY RUN: no AWS calls were made.',
             f'stack {STACK}  stage {args.stage}  profile {args.profile}  region {args.region}',
             'parameters: ' + ', '.join(f'{k}={v}' for k, v in _params(args).items()),
             f'tags: {TAGS}', 'resources:']
    lines += [f'  {name}: {res["Type"]}' for name, res in sorted(t['Resources'].items())]
    lines += [f'cost ceiling ${args.ceiling_usd} (Bedrock ledger capped at ${args.budget_usd}; infrastructure for '
              '< 24 h ≈ $0.05; no CMK, NAT, ECR or provisioned capacity)',
              'rollback: CloudFormation rolls back a failed create or update automatically',
              f'teardown: python -m src.agentroute.deploy teardown --profile {args.profile} --region {args.region} '
              '(empties the bucket, deletes the stack, then checks that no project=agentroute resources remain)']
    return '\n'.join(lines)


def _sam(args, *cmd):
    sam = DEFAULTS['tools'] / 'sam'
    full = [str(sam), *cmd, '--region', args.region, '--profile', args.profile]
    print('$', ' '.join(full))
    subprocess.run(full, check=True, cwd=ROOT, env={**os.environ, 'SAM_CLI_TELEMETRY': '0'})


def deploy_stack(args):
    if not (DEFAULTS['out'] / 'route.zip').exists():
        raise DeployError('build/07/route.zip is missing: run `deploy package` first')
    _sam(args, 'deploy', '--template-file', str(TEMPLATE), '--stack-name', STACK, '--resolve-s3',
         '--capabilities', 'CAPABILITY_IAM', '--no-confirm-changeset', '--no-fail-on-empty-changeset',
         '--parameter-overrides', *[f'{k}={v}' for k, v in _params(args).items()],
         '--tags', *[f'{k}={v}' for k, v in TAGS.items()])


def teardown(args, session):
    cfn = session.client('cloudformation')
    outputs = {}
    try:
        stack = cfn.describe_stacks(StackName=STACK)['Stacks'][0]
        outputs = {o['OutputKey']: o['OutputValue'] for o in stack.get('Outputs', [])}
    except Exception as exc:  # noqa: BLE001 - a missing stack is fine for teardown
        print(f'stack not found ({type(exc).__name__}); checking for leftovers')
    bucket = outputs.get('DataBucket')
    if bucket:
        s3 = session.client('s3')
        for page in s3.get_paginator('list_objects_v2').paginate(Bucket=bucket):
            keys = [{'Key': o['Key']} for o in page.get('Contents', [])]
            if keys:
                s3.delete_objects(Bucket=bucket, Delete={'Objects': keys, 'Quiet': True})
        _sam(args, 'delete', '--stack-name', STACK, '--no-prompts')
    managed = _remove_sam_bucket_if_ours(session)
    left = leftovers(session)
    return {'bucket_emptied': bool(bucket), 'sam_managed_stack': managed, 'leftovers': left,
            'clean': not any(v for k, v in left.items() if k != 'stacks') and all(v == 'absent' for v in left['stacks'].values())}


def leftovers(session):
    """Measured after teardown: what still exists, by direct read-only calls per resource type (07-L7)."""
    cfn = session.client('cloudformation')
    stacks = {}
    for name in (STACK, MANAGED):
        try:
            status = cfn.describe_stacks(StackName=name)['Stacks'][0]['StackStatus']
            stacks[name] = 'absent' if status == 'DELETE_COMPLETE' else status
        except Exception:  # noqa: BLE001 - describe_stacks raises for a deleted stack
            stacks[name] = 'absent'
    tagged = session.client('resourcegroupstaggingapi').get_resources(
        TagFilters=[{'Key': 'project', 'Values': ['agentroute']}])['ResourceTagMappingList']
    return {
        'stacks': stacks,
        'tagged': [r['ResourceARN'].rsplit(':', 1)[-1] for r in tagged],
        'iam_roles': [r['RoleName'] for page in session.client('iam').get_paginator('list_roles').paginate()
                      for r in page['Roles'] if r['RoleName'].startswith(STACK)],
        'log_groups': [g['logGroupName'] for g in session.client('logs').describe_log_groups(
            logGroupNamePrefix='/aws/lambda/agentroute')['logGroups']],
        'tables': [t for t in session.client('dynamodb').list_tables()['TableNames'] if t.startswith(STACK)],
        'buckets': [b['Name'] for b in session.client('s3').list_buckets()['Buckets']
                    if b['Name'].startswith(STACK) or b['Name'].startswith(MANAGED)],
        'functions': [f['FunctionName'] for f in session.client('lambda').list_functions()['Functions']
                      if f['FunctionName'].startswith('agentroute-')],
        'state_machines': [m['name'] for m in session.client('stepfunctions').list_state_machines()['stateMachines']
                           if m['name'].startswith('agentroute-')],
        'alarms': [a['AlarmName'] for a in session.client('cloudwatch').describe_alarms(
            AlarmNamePrefix=STACK)['MetricAlarms']],
        'apis': [a['Name'] for a in session.client('apigatewayv2').get_apis()['Items'] if a['Name'].startswith(STACK)],
    }


MANAGED = 'aws-sam-cli-managed-default'


def _remove_sam_bucket_if_ours(session):
    """`sam deploy --resolve-s3` creates a shared deploy-bucket stack. Delete it only if 07 preflight saw none."""
    pre = ROOT / 'runs' / '07-aws' / 'preflight.json'
    if not pre.exists() or json.loads(pre.read_text()).get('stacks', {}).get(MANAGED) != 'absent':
        return 'kept (existed before 07 or no preflight record)'
    cfn = session.client('cloudformation')
    try:
        stack = cfn.describe_stacks(StackName=MANAGED)['Stacks'][0]
    except Exception:  # noqa: BLE001 - already gone
        return 'absent'
    bucket = {o['OutputKey']: o['OutputValue'] for o in stack.get('Outputs', [])}.get('SourceBucket')
    if bucket:
        s3 = session.client('s3')
        for page in s3.get_paginator('list_object_versions').paginate(Bucket=bucket):
            objs = [{'Key': v['Key'], 'VersionId': v['VersionId']}
                    for v in page.get('Versions', []) + page.get('DeleteMarkers', [])]
            if objs:
                s3.delete_objects(Bucket=bucket, Delete={'Objects': objs, 'Quiet': True})
    cfn.delete_stack(StackName=MANAGED)
    cfn.get_waiter('stack_delete_complete').wait(StackName=MANAGED)
    return 'deleted (created by 07)'


def main(argv=None, aws=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.deploy', description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest='cmd', required=True)
    for name in ('plan', 'deploy'):
        p = sub.add_parser(name)
        p.add_argument('--stage', required=True)
        p.add_argument('--profile', required=True)
        p.add_argument('--region', required=True)
        p.add_argument('--ceiling-usd', required=True)
        p.add_argument('--budget-usd', default='0.50')
        p.add_argument('--deadline-ms', type=int, default=30_000)
        p.add_argument('--fault-injection', choices=('off', 'on'), default='off')
        p.add_argument('--route-memory-mb', type=int, default=1536)
        p.add_argument('--gates', type=Path, default=DEFAULTS['gates'])
        p.add_argument('--seal', type=Path, default=DEFAULTS['seal'])
    pk = sub.add_parser('package')
    pk.add_argument('--site', type=Path, default=DEFAULTS['out'] / 'site')
    pk.add_argument('--skip-install', action='store_true')
    td = sub.add_parser('teardown')
    td.add_argument('--profile', required=True)
    td.add_argument('--region', required=True)
    args = parser.parse_args(argv)
    try:
        if args.cmd in ('plan', 'deploy'):
            check_promotion(args.stage, args.gates, args.seal)
            if args.region != 'us-east-2':
                raise DeployError('the approved region is us-east-2')
            if args.cmd == 'plan':
                print(plan_text(args))
                return 0
            deploy_stack(args)
        elif args.cmd == 'package':
            if not args.skip_install:
                install_wheels(args.site, DEFAULTS['requirements'])
            m = build_bundle(DEFAULTS['out'], args.site, DEFAULTS['policy'], DEFAULTS['artifact'],
                             DEFAULTS['prices'], DEFAULTS['requirements'])
            print(f"wrote build/07/route.zip: {m['unzipped_bytes']:,} bytes unzipped, {len(m['files'])} files, "
                  f"sha {m['zip_sha256'][:12]}")
        else:
            import boto3
            session = aws or boto3.Session(profile_name=args.profile, region_name=args.region)
            result = teardown(args, session)
            from .aws_checks import mask, write_evidence
            write_evidence('teardown', {**result, 'at': __import__('time').strftime('%Y-%m-%dT%H:%M:%S%z')})
            print(mask(json.dumps(result, indent=2)))
            return 0 if result['clean'] else 4
    except (DeployError, subprocess.CalledProcessError, OSError, ValueError) as exc:
        print(str(exc)[:400], file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
