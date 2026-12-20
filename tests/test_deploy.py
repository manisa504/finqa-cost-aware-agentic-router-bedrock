"""07-A template structure, 07-E promotion gate and dry run, 07-F package (all offline)."""
import contextlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from _support import ROOT
from src.agentroute import deploy

TEMPLATE = ROOT / 'infra' / 'template.json'
TAGGABLE = {'AWS::Serverless::Function', 'AWS::Serverless::HttpApi', 'AWS::Serverless::StateMachine',
            'AWS::S3::Bucket', 'AWS::DynamoDB::Table', 'AWS::Logs::LogGroup', 'AWS::CloudWatch::Alarm'}


def _actions(statement):
    a = statement.get('Action', [])
    return [a] if isinstance(a, str) else a


class TemplateTests(unittest.TestCase):
    """07-A"""

    @classmethod
    def setUpClass(cls):
        cls.t = json.loads(TEMPLATE.read_text())
        cls.r = cls.t['Resources']

    def of(self, kind):
        return {k: v for k, v in self.r.items() if v['Type'] == kind}

    def test_stage_and_parameters(self):
        self.assertEqual(self.t['Transform'], 'AWS::Serverless-2016-10-31')
        self.assertEqual(self.t['Parameters']['Stage']['AllowedValues'], ['staging'])
        self.assertEqual(self.t['Parameters']['FaultInjection']['Default'], 'off')

    def test_api_requires_iam_auth(self):
        apis = self.of('AWS::Serverless::HttpApi')
        self.assertEqual(len(apis), 1)
        auth = next(iter(apis.values()))['Properties']['Auth']
        self.assertEqual((auth['DefaultAuthorizer'], auth['EnableIamAuthorizer']), ('AWS_IAM', True))
        routes = []
        for fn in self.of('AWS::Serverless::Function').values():
            for ev in fn['Properties'].get('Events', {}).values():
                self.assertEqual(ev['Type'], 'HttpApi')
                self.assertNotIn('Auth', ev['Properties'])              # no route opts out of IAM
                routes.append((ev['Properties']['Method'], ev['Properties']['Path']))
        self.assertEqual(sorted(routes), [('GET', '/tasks/{task_key}'), ('POST', '/tasks')])

    def test_state_machine_standard_with_catch(self):
        sm = next(iter(self.of('AWS::Serverless::StateMachine').values()))['Properties']
        self.assertEqual(sm['Type'], 'STANDARD')
        route = sm['Definition']['States']['Route']
        self.assertEqual(route['Catch'][0]['ErrorEquals'], ['States.ALL'])
        failed = sm['Definition']['States'][route['Catch'][0]['Next']]
        self.assertEqual(failed['Resource'], 'arn:aws:states:::dynamodb:updateItem')
        self.assertIn("'failed'", json.dumps(failed) .replace('"failed"', "'failed'"))
        self.assertIn('TimeoutSeconds', route)

    def test_bucket_private_encrypted_tls_only(self):
        bucket = next(iter(self.of('AWS::S3::Bucket').values()))['Properties']
        self.assertEqual(bucket['PublicAccessBlockConfiguration'],
                         {k: True for k in ('BlockPublicAcls', 'BlockPublicPolicy', 'IgnorePublicAcls',
                                            'RestrictPublicBuckets')})
        self.assertEqual(bucket['BucketEncryption']['ServerSideEncryptionConfiguration'][0]
                         ['ServerSideEncryptionByDefault']['SSEAlgorithm'], 'AES256')
        self.assertEqual(bucket['LifecycleConfiguration']['Rules'][0]['ExpirationInDays'], 7)
        policy = next(iter(self.of('AWS::S3::BucketPolicy').values()))['Properties']['PolicyDocument']
        deny = [s for s in policy['Statement'] if s['Effect'] == 'Deny']
        self.assertEqual(deny[0]['Condition'], {'Bool': {'aws:SecureTransport': 'false'}})

    def test_logs_retention_and_tags(self):
        groups = self.of('AWS::Logs::LogGroup')
        self.assertEqual(len(groups), 3)
        self.assertTrue(all(g['Properties']['RetentionInDays'] == 7 for g in groups.values()))
        for fn in self.of('AWS::Serverless::Function').values():
            self.assertIn('LogGroup', fn['Properties']['LoggingConfig'])
        glob = self.t['Globals']['Function']['Tags']
        for name, res in self.r.items():
            if res['Type'] not in TAGGABLE:
                continue
            with self.subTest(name):
                tags = res['Properties'].get('Tags', glob if res['Type'] == 'AWS::Serverless::Function' else None)
                if isinstance(tags, list):
                    tags = {t['Key']: t['Value'] for t in tags}
                self.assertEqual(tags.get('project'), 'agentroute')
                self.assertIn('stage', tags)

    def test_least_privilege(self):
        for name, fn in self.of('AWS::Serverless::Function').items():
            for pol in fn['Properties']['Policies']:
                for st in pol['Statement']:
                    for action in _actions(st):
                        with self.subTest(name=name, action=action):
                            self.assertNotIn('*', action)
                    res = st['Resource'] if isinstance(st['Resource'], list) else [st['Resource']]
                    self.assertNotIn('*', res)
        route = self.r['RouteFunction']['Properties']['Policies']
        bedrock = [st for p in route for st in p['Statement'] if 'bedrock:InvokeModel' in _actions(st)][0]
        arns = json.dumps(bedrock['Resource'])
        for m in ('nova-micro-v1:0', 'nova-lite-v1:0', 'nova-pro-v1:0'):
            self.assertIn(m, arns)
        self.assertNotIn('claude', arns)

    def test_alarms(self):
        metrics = sorted(a['Properties']['MetricName'] for a in self.of('AWS::CloudWatch::Alarm').values())
        self.assertEqual(metrics, ['BudgetRemainingFraction', 'Errors', 'ExecutionsFailed'])

    def test_functions_runtime(self):
        for fn in self.of('AWS::Serverless::Function').values():
            p = fn['Properties']
            self.assertEqual((p['Runtime'], p['Architectures']), ('python3.12', ['arm64']))
            self.assertEqual(p['CodeUri'], '../build/07/route.zip')


class PromotionTests(unittest.TestCase):
    """07-E"""

    def files(self, tmp, verdict, sha='a' * 64, seal_sha='a' * 64):
        gates = Path(tmp) / 'gates.json'
        gates.write_text(json.dumps({'verdict': verdict, 'policy': {'name': 'p', 'sha256': sha}}))
        seal = Path(tmp) / 'seal.json'
        seal.write_text(json.dumps({'policy_sha256': seal_sha}))
        return gates, seal

    def test_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            gates, seal = self.files(tmp, 'failed')
            deploy.check_promotion('staging', gates, seal)                      # staging always allowed
            for stage in ('prod', 'production', ''):
                with self.subTest(stage), self.assertRaisesRegex(deploy.DeployError, 'promotion'):
                    deploy.check_promotion(stage, gates, seal)
            gates, seal = self.files(tmp, 'inconclusive')
            with self.assertRaises(deploy.DeployError):
                deploy.check_promotion('prod', gates, seal)
            gates, seal = self.files(tmp, 'pass', sha='b' * 64)                # passed, but not the sealed policy
            with self.assertRaisesRegex(deploy.DeployError, 'seal'):
                deploy.check_promotion('prod', gates, seal)
            gates, seal = self.files(tmp, 'pass')
            deploy.check_promotion('prod', gates, seal)

    def test_real_gates_block_prod(self):
        with self.assertRaises(deploy.DeployError):
            deploy.check_promotion('prod', ROOT / 'runs' / '06' / 'gates.json', ROOT / 'policies' / 'heldout_seal.json')

    def test_dry_run_makes_no_aws_calls(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = deploy.main(['plan', '--stage', 'staging', '--profile', 'research', '--region', 'us-east-2',
                                '--ceiling-usd', '2'], aws=None)
        self.assertEqual(code, 0)
        text = out.getvalue()
        for word in ('DRY RUN', 'agentroute-staging', 'us-east-2', 'RouteFunction', 'teardown'):
            self.assertIn(word, text)
        self.assertEqual(deploy.main(['plan', '--stage', 'prod', '--profile', 'research', '--region', 'us-east-2',
                                      '--ceiling-usd', '2'], aws=None), 1)


class PackageTests(unittest.TestCase):
    """07-F"""

    def site(self, tmp, reqs, missing=None, wrong=None):
        site = Path(tmp) / 'site'
        for name, version in reqs.items():
            if name == missing:
                continue
            dist = site / f'{deploy.dist_name(name)}-{wrong if name == wrong and wrong else version}.dist-info'
            dist.mkdir(parents=True)
            (dist / 'METADATA').write_text(f'Name: {name}\nVersion: {version}\n')
        (site / 'pkg.py').write_text('X = 1\n')
        (site / 'lib' / 'tests').mkdir(parents=True)
        (site / 'lib' / 'tests' / 'test_lib.py').write_text('Y = 2\n')            # library test suites are left out
        return site

    def artifact(self, tmp):
        from test_train import build_fixture, write_outcomes
        from src.agentroute.outputs import write_dir
        from src.agentroute.train import run_train
        data, splits, man = build_fixture(Path(tmp))
        write_dir(Path(tmp) / 'artifact', run_train(data, splits, write_outcomes(Path(tmp), man['splits']['train']),
                                                    grid='test'))
        return Path(tmp) / 'artifact'

    def test_package_and_parity(self):
        from src.agentroute.selection import load_predictor
        reqs = deploy.read_requirements(ROOT / 'requirements-lambda.txt')
        self.assertNotIn('awscrt', reqs)
        with tempfile.TemporaryDirectory() as tmp:
            art = self.artifact(tmp)
            policy = Path(tmp) / 'policy.json'
            policy.write_text('{"sha256": "x"}')
            out = Path(tmp) / 'out'
            manifest = deploy.build_bundle(out, self.site(tmp, reqs), policy, art,
                                           ROOT / 'data' / 'pricing' / 'bedrock_us-east-2_2026-12-19_v2.json',
                                           ROOT / 'requirements-lambda.txt')
            self.assertLessEqual(manifest['unzipped_bytes'], deploy.LAMBDA_UNZIPPED_LIMIT)
            self.assertEqual(manifest['packages'], reqs)
            with zipfile.ZipFile(out / 'route.zip') as z:
                names = set(z.namelist())
                z.extractall(Path(tmp) / 'x')
            for need in ('src/agentroute/aws_handlers.py', 'bundle/policy.json', 'bundle/prices.json',
                         'bundle/artifact/manifest.json', 'pkg.py'):
                self.assertIn(need, names)
            self.assertFalse(any('tests/' in n or n.endswith('.pyc') for n in names))
            for name, sha in manifest['files'].items():
                import hashlib
                self.assertEqual(hashlib.sha256((Path(tmp) / 'x' / name).read_bytes()).hexdigest(), sha)
            local, _, _ = load_predictor(art)
            packed, _, _ = load_predictor(Path(tmp) / 'x' / 'bundle' / 'artifact')
            from test_train import build_fixture  # noqa: F401
            req = {'id': 'x', 'question': 'what is the change in revenue from 2012 to 2013?',
                   'pre_text': ['a'], 'table': [['', '2013'], ['revenue', '107']], 'post_text': []}
            for m, p in local(req).items():
                self.assertLessEqual(abs(p - packed(req)[m]), 1e-9)

    def test_lambda_pins_match_requirements(self):
        """07-F (REVIEW 07 G2): the Lambda pins are the project pins, minus awscrt (login credentials only)."""
        project = deploy.read_requirements(ROOT / 'requirements.txt')
        lam = deploy.read_requirements(ROOT / 'requirements-lambda.txt')
        self.assertEqual(lam, {k: v for k, v in project.items() if k != 'awscrt'})

    def test_package_refuses_wrong_or_missing_pins(self):
        reqs = deploy.read_requirements(ROOT / 'requirements-lambda.txt')
        with tempfile.TemporaryDirectory() as tmp:
            art = Path(tmp) / 'art'
            art.mkdir()
            (art / 'manifest.json').write_text('{}')
            policy = Path(tmp) / 'p.json'
            policy.write_text('{}')
            prices = ROOT / 'data' / 'pricing' / 'bedrock_us-east-2_2026-12-19_v2.json'
            for kw in ({'missing': 'numpy'}, {'wrong': 'scipy'}):
                with tempfile.TemporaryDirectory() as t2, self.subTest(**kw):
                    with self.assertRaisesRegex(deploy.DeployError, 'pinned'):
                        deploy.build_bundle(Path(t2) / 'o', self.site(t2, reqs, **{k: v for k, v in kw.items()}),
                                            policy, art, prices, ROOT / 'requirements-lambda.txt')


class _Client:
    def __init__(self, calls):
        self.calls = calls

    def __getattr__(self, name):
        def call(**kw):
            if name == 'describe_stacks':
                raise RuntimeError('does not exist')
            return self.calls[name]
        return call

    def get_paginator(self, name):
        calls = self.calls

        class P:
            def paginate(self, **kw):
                return [calls[name]]
        return P()


class _Session:
    def __init__(self, extra=None):
        self.calls = {'get_resources': {'ResourceTagMappingList': []}, 'list_roles': {'Roles': []},
                      'describe_log_groups': {'logGroups': []}, 'list_tables': {'TableNames': []},
                      'list_buckets': {'Buckets': []}, 'list_functions': {'Functions': []},
                      'list_state_machines': {'stateMachines': []}, 'describe_alarms': {'MetricAlarms': []},
                      'get_apis': {'Items': []}}
        self.calls.update(extra or {})

    def client(self, name):
        return _Client(self.calls)


class TeardownTests(unittest.TestCase):
    """07-L7 support (REVIEW 07 G3): leftovers are measured per resource type, including IAM roles."""

    def test_clean_and_leftover(self):
        clean = deploy.leftovers(_Session())
        self.assertEqual(clean['stacks'], {deploy.STACK: 'absent', deploy.MANAGED: 'absent'})
        self.assertFalse(any(v for k, v in clean.items() if k != 'stacks'))
        left = deploy.leftovers(_Session({'list_roles': {'Roles': [{'RoleName': 'agentroute-staging-RouteRole-X'},
                                                                   {'RoleName': 'other-role'}]}}))
        self.assertEqual(left['iam_roles'], ['agentroute-staging-RouteRole-X'])


if __name__ == '__main__':
    unittest.main()
