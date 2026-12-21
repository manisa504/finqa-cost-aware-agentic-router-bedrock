"""Generate the AgentRoute architecture diagrams as draw.io files (official AWS Architecture Icons, mxgraph.aws4).

Usage:
    python docs/architecture/generate_diagrams.py            # writes docs/architecture/*.drawio
    scripts/render_diagrams.sh                               # exports *.png (diagram embedded, editable in draw.io)

Every resource shown here exists in infra/template.json or in the local code under src/agentroute.
"""
import html
from pathlib import Path

OUT = Path(__file__).resolve().parent

# AWS Architecture Icons category colours (as used by the draw.io AWS 2024 palette).
C = {'ml': '#01A88D', 'compute': '#ED7100', 'integration': '#E7157B', 'database': '#C925D1', 'storage': '#7AA116',
     'mgmt': '#E7157B', 'security': '#DD344C', 'cost': '#7AA116', 'ink': '#232F3E', 'general': '#232F3D'}
SERVICES = {'bedrock': 'ml', 'lambda': 'compute', 'api_gateway': 'integration', 'step_functions': 'integration',
            'dynamodb': 'database', 's3': 'storage', 'cloudwatch_2': 'mgmt', 'cloudformation': 'mgmt',
            'identity_and_access_management': 'security', 'cost_explorer': 'cost'}
RESOURCES = {'lambda_function': 'compute', 'table': 'database', 'bucket': 'storage', 'alarm': 'mgmt', 'logs': 'mgmt',
             'role': 'security', 'permissions': 'security', 'user': 'general', 'client': 'general', 'documents': 'general',
             'traditional_server': 'general'}


class Diagram:
    def __init__(self, name, title, subtitle, width, height):
        self.name, self.cells, self.n = name, [], 0
        self.width, self.height = width, height
        self.text('title', f'<b>{title}</b>', 20, 10, width - 40, 30, size=20)
        self.text('subtitle', subtitle, 20, 40, width - 40, 22, size=12, color='#545B64')

    def _id(self, prefix):
        self.n += 1
        return f'{prefix}{self.n}'

    def _vertex(self, value, style, x, y, w, h, cid=None):
        cid = cid or self._id('v')
        self.cells.append(f'<mxCell id="{cid}" value="{html.escape(value, quote=True)}" style="{style}" vertex="1" parent="1">'
                          f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>')
        return cid

    def service(self, label, icon, x, y, size=56):
        style = (f'sketch=0;outlineConnect=0;fontColor={C["ink"]};fillColor={C[SERVICES[icon]]};strokeColor=#ffffff;dashed=0;'
                 'verticalLabelPosition=bottom;verticalAlign=top;align=center;html=1;fontSize=11;fontStyle=0;aspect=fixed;'
                 f'shape=mxgraph.aws4.resourceIcon;resIcon=mxgraph.aws4.{icon};')
        return self._vertex(label, style, x, y, size, size)

    def resource(self, label, shape, x, y, size=44, side='bottom'):
        pos = ('verticalLabelPosition=bottom;verticalAlign=top;align=center;' if side == 'bottom' else
               'labelPosition=right;verticalLabelPosition=middle;verticalAlign=middle;align=left;spacingLeft=4;')
        style = (f'sketch=0;outlineConnect=0;fontColor={C["ink"]};gradientColor=none;fillColor={C[RESOURCES[shape]]};'
                 f'strokeColor=none;dashed=0;{pos}html=1;fontSize=11;'
                 f'fontStyle=0;aspect=fixed;pointerEvents=1;shape=mxgraph.aws4.{shape};')
        return self._vertex(label, style, x, y, size, size)

    def group(self, label, kind, x, y, w, h, indent=10):
        kinds = {'cloud': ('group_aws_cloud_alt', '#232F3E', '#232F3E', 0),
                 'region': ('group_region', '#00A4A6', '#147EBA', 1),
                 'local': ('group_corporate_data_center', '#7D8998', '#5A6C86', 0),
                 'workflow': ('group_aws_step_functions_workflow', '#CD2264', '#CD2264', 0)}
        if kind == 'generic':
            style = (f'rounded=0;fillColor=none;strokeColor=#5A6C86;dashed=1;verticalAlign=top;align=left;spacingLeft={indent};'
                     'fontColor=#5A6C86;html=1;whiteSpace=wrap;fontSize=12;container=0;')
        else:
            gr, stroke, font, dashed = kinds[kind]
            style = ('points=[];outlineConnect=0;gradientColor=none;html=1;whiteSpace=wrap;fontSize=12;fontStyle=0;'
                     f'container=0;collapsible=0;shape=mxgraph.aws4.group;grIcon=mxgraph.aws4.{gr};strokeColor={stroke};'
                     f'fillColor=none;verticalAlign=top;align=left;spacingLeft=30;fontColor={font};dashed={dashed};')
        return self._vertex(label, style, x, y, w, h)

    def box(self, label, x, y, w, h, fill='#F2F3F3', stroke='#879196', size=11, bold=False):
        style = (f'rounded=1;arcSize=8;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};fontColor={C["ink"]};'
                 f'fontSize={size};fontStyle={1 if bold else 0};spacing=6;')
        return self._vertex(label, style, x, y, w, h)

    def diamond(self, label, x, y, w, h):
        style = (f'rhombus;whiteSpace=wrap;html=1;fillColor=#FFFFFF;strokeColor=#879196;fontColor={C["ink"]};fontSize=10;')
        return self._vertex(label, style, x, y, w, h)

    def text(self, cid, label, x, y, w, h, size=11, color='#232F3E', align='left'):
        style = (f'text;html=1;whiteSpace=wrap;fontSize={size};fontColor={color};align={align};verticalAlign=top;'
                 'strokeColor=none;fillColor=none;')
        return self._vertex(label, style, x, y, w, h, cid=cid if cid != '_' else None)

    def note(self, label, x, y, w, h, size=10):
        return self.text('_', label, x, y, w, h, size=size, color='#545B64')

    def badge(self, number, x, y):
        style = ('ellipse;whiteSpace=wrap;html=1;aspect=fixed;fillColor=#232F3E;strokeColor=none;fontColor=#FFFFFF;'
                 'fontSize=11;fontStyle=1;')
        return self._vertex(str(number), style, x, y, 22, 22)

    def edge(self, src, tgt, label='', dashed=False, exit=None, entry=None, color='#545B64', both=False, points=()):
        style = (f'edgeStyle=orthogonalEdgeStyle;rounded=1;html=1;endArrow=block;endFill=1;strokeColor={color};'
                 f'strokeWidth=1.5;fontSize=10;fontColor={C["ink"]};labelBackgroundColor=#FFFFFF;')
        if dashed:
            style += 'dashed=1;'
        if both:
            style += 'startArrow=block;startFill=1;'
        if exit:
            style += f'exitX={exit[0]};exitY={exit[1]};exitDx=0;exitDy=0;'
        if entry:
            style += f'entryX={entry[0]};entryY={entry[1]};entryDx=0;entryDy=0;'
        pts = ''.join(f'<mxPoint x="{px}" y="{py}"/>' for px, py in points)
        geo = f'<mxGeometry relative="1" as="geometry"><Array as="points">{pts}</Array></mxGeometry>' if pts else \
            '<mxGeometry relative="1" as="geometry"/>'
        cid = self._id('e')
        self.cells.append(f'<mxCell id="{cid}" value="{html.escape(label, quote=True)}" style="{style}" edge="1" parent="1" '
                          f'source="{src}" target="{tgt}">{geo}</mxCell>')
        return cid

    def write(self):
        body = ''.join(self.cells)
        xml = (f'<mxfile host="agentroute"><diagram name="{self.name}" id="{self.name}"><mxGraphModel dx="0" dy="0" grid="0" '
               f'gridSize="10" guides="1" page="0" pageWidth="{self.width}" pageHeight="{self.height}" background="#FFFFFF" '
               f'math="0" shadow="0"><root><mxCell id="0"/><mxCell id="1" parent="0"/>{body}</root></mxGraphModel>'
               '</diagram></mxfile>\n')
        (OUT / f'{self.name}.drawio').write_text(xml, encoding='utf-8')


def system_overview():
    d = Diagram('01-system-overview', 'AgentRoute: end-to-end system',
                'Local ML pipeline (left) calls Amazon Bedrock for data collection; the frozen router is deployed as a '
                'serverless stack (right).', 1280, 760)
    d.group('Local workstation (Python 3.12, offline tests, no paid calls in tests)', 'local', 20, 80, 420, 640)
    data = d.box('<b>FinQA data and splits</b><br>about 2,000 questions, grouped by company-year<br>train 1,000 · validation 500 · held-out 500', 60, 130, 340, 70)
    bench = d.box('<b>Bench harness</b><br>budget reservation · fsynced journal<br>resume without rebilling', 60, 240, 340, 70)
    grader = d.box('<b>Grader 02.2 + validator v1</b><br>frozen unit rules · label-free answer checks', 60, 350, 340, 60)
    learn = d.box('<b>Predictors 04.2 + policy 05.1</b><br>per-model P(correct) from pre-call features<br>32 policies compared on validation, then frozen (sha-pinned)', 60, 450, 340, 80)
    dash = d.box('<b>Dashboard, demo and model card</b><br>Streamlit · static summary · built from recorded runs', 60, 570, 340, 60)
    d.edge(data, bench, 'questions + context (no answers)')
    d.edge(bench, grader, 'responses, tokens, latency')
    d.edge(grader, learn, 'outcomes (train / validation)')
    d.edge(learn, dash, 'held-out results')

    d.group('AWS Cloud', 'cloud', 500, 80, 760, 640)
    d.group('Region us-east-2', 'region', 530, 120, 700, 450)
    bedrock = d.service('<b>Amazon Bedrock</b><br>Nova Micro · Lite · Pro<br>(us. cross-Region inference profiles)', 'bedrock', 590, 190, 64)
    stack = d.group('Serverless router (staging)', 'generic', 800, 180, 400, 250)
    api = d.service('API Gateway<br>HTTP API, IAM auth', 'api_gateway', 830, 225)
    sfn = d.service('Step Functions<br>Standard', 'step_functions', 950, 225)
    lam = d.service('Lambda<br>Submit · Status · Route', 'lambda', 1070, 225)
    d.service('DynamoDB<br>tasks + budget ledger', 'dynamodb', 890, 330)
    d.service('S3<br>private', 's3', 1010, 330)
    d.service('CloudWatch<br>logs · alarms', 'cloudwatch_2', 1120, 330)
    cfn = d.service('<b>CloudFormation (AWS SAM)</b><br>deploy · rollback · teardown', 'cloudformation', 590, 430, 64)
    ce = d.service('<b>Cost Explorer</b><br>billing reconciliation', 'cost_explorer', 590, 610, 56)
    d.edge(api, sfn)
    d.edge(sfn, lam)
    d.edge(bench, bedrock, 'Converse API (temperature 0, ≤ 512 output tokens)', both=True, exit=(1, 0.5), entry=(0, 0.5))
    d.edge(learn, cfn, 'frozen bundle (SAM deploy)', exit=(1, 0.5), entry=(0, 0.5))
    d.edge(cfn, stack, 'creates stack', dashed=True, exit=(1, 0.5), entry=(0.15, 1), points=[(860, 462)])
    d.edge(lam, bedrock, 'InvokeModel (routed model)', exit=(0.5, 0), entry=(0.5, 0), points=[(1098, 160), (622, 160)])
    d.edge(ce, dash, 'billed vs estimated cost', dashed=True, exit=(0, 0.5), entry=(1, 0.5))
    d.write()


def request_path():
    d = Diagram('02-serverless-request-path', 'Serverless request path (07 staging)',
                'Asynchronous API: submit returns 202 at once; a Step Functions Standard workflow routes the task; the '
                'client polls status.', 1540, 800)
    user = d.resource('Client<br>(SigV4-signed)', 'user', 30, 330, 48)
    d.group('AWS Cloud', 'cloud', 120, 80, 1400, 700)
    d.group('Region us-east-2 · stack agentroute-staging', 'region', 140, 120, 1360, 640)
    api = d.service('<b>API Gateway</b><br>HTTP API · AWS_IAM auth<br>5 rps, burst 10', 'api_gateway', 210, 326)
    submit = d.resource('<b>Submit</b> λ<br>POST /tasks', 'lambda_function', 420, 222, 44)
    status = d.resource('<b>Status</b> λ<br>GET /tasks/{task_key}', 'lambda_function', 420, 480, 44)
    bucket = d.resource('<b>S3 data bucket</b><br>requests/ · results/', 'bucket', 640, 130, 44)
    tasks = d.resource('<b>Tasks table</b><br>pk tkey = sha256(request_id)', 'table', 640, 480, 44)
    d.group('Step Functions workflow (Standard)', 'workflow', 790, 160, 340, 260)
    route_t = d.box('<b>Route</b><br>lambda:invoke · 90 s timeout<br>2 retries on Lambda errors', 820, 215, 280, 60)
    mark = d.box('<b>MarkFailed</b><br>dynamodb:updateItem<br>IF attribute_not_exists(result_json)', 820, 325, 280, 60)
    route = d.resource('<b>Route</b> λ<br>arm64 · policy bundle<br>in the package', 'lambda_function', 1220, 440, 48, side='right')
    bedrock = d.service('<b>Amazon Bedrock</b><br>Nova Micro · Lite · Pro', 'bedrock', 1400, 300, 56)
    cw = d.service('<b>CloudWatch</b><br>logs (7 days) · EMF metric<br>3 alarms', 'cloudwatch_2', 1400, 560, 56)
    ledger = d.resource('<b>Ledger table</b><br>conditional reserve / settle', 'table', 1060, 640, 44)

    d.badge(1, 140, 318)
    d.edge(user, api, 'HTTPS', exit=(1, 0.5), entry=(0, 0.5))
    d.badge(2, 290, 296)
    d.edge(api, submit, 'POST', exit=(1, 0.3), entry=(0, 0.5))
    d.edge(api, status, 'GET', exit=(1, 0.7), entry=(0, 0.5))
    d.badge(3, 590, 120)
    d.edge(submit, bucket, 'PutObject requests/', exit=(1, 0.2), entry=(0, 0.5))
    d.edge(submit, tasks, 'PutItem IF new (else 409)', exit=(0.5, 1), entry=(0.5, 0), points=[(442, 420), (662, 420)])
    d.badge(4, 700, 218)
    d.edge(submit, route_t, 'StartExecution', exit=(1, 0.5), entry=(0, 0.5))
    d.edge(route_t, mark, 'Catch States.ALL')
    d.edge(mark, tasks, 'status = failed', exit=(0, 0.5), entry=(1, 0.3), points=[(740, 355), (740, 493)])
    d.badge(5, 1150, 205)
    d.edge(route_t, route, 'invoke', exit=(1, 0.5), entry=(0, 0.3), points=[(1170, 245), (1170, 454)])
    d.badge(6, 1150, 630)
    d.edge(route, ledger, 'reserve → settle', exit=(0.25, 1), entry=(1, 0.5), points=[(1232, 662)])
    d.edge(route, tasks, 'claim lease · write result', exit=(0, 0.8), entry=(1, 0.7), points=[(1195, 478), (1195, 511)])
    d.edge(route, bucket, 'Get requests/ · Put results/', dashed=True, exit=(0.25, 0), entry=(0.5, 0), points=[(1232, 110), (662, 110)])
    d.badge(7, 1330, 290)
    d.edge(route, bedrock, 'InvokeModel', exit=(0.75, 0), entry=(0, 0.5), points=[(1256, 328)])
    d.edge(route, cw, 'redacted JSON logs · EMF', dashed=True, exit=(0.75, 1), entry=(0, 0.5), points=[(1256, 588)])
    d.badge(8, 540, 470)
    d.edge(status, tasks, 'GetItem', exit=(1, 0.5), entry=(0, 0.5))
    d.note('<b>Steps</b><br>1 Client signs the request (SigV4); unsigned calls get 403.<br>2 API Gateway routes POST and GET.<br>'
           '3 Submit stores the request and creates the task once (idempotent).<br>4 Submit starts a Standard execution.<br>'
           '5 The workflow invokes Route; any error is caught and the task is marked failed.<br>'
           '6 Route claims the task and reserves budget before any call.<br>7 Route calls the chosen Bedrock model, validates, settles.<br>'
           '8 The client polls Status until the task is terminal.', 170, 600, 440, 140)
    d.write()


def routing_decision():
    d = Diagram('03-routing-decision', 'Inside the Route Lambda: one routing decision',
                'Pre-call features only. Labels, reasoning programs, retrieval ranks and post-call telemetry never enter '
                'the router.', 1320, 640)
    d.group('Route Lambda (python3.12, arm64) · frozen policy learned(0.75), predictors 04.2, validator v1', 'generic', 20, 80, 1050, 530, indent=40)
    d.resource('', 'lambda_function', 30, 88, 28)
    steps = [
        ('<b>1 Load request</b><br>exact keys, size limits<br>(financial text is data, never executed)', 60, 140),
        ('<b>2 Claim task</b><br>conditional lease, so a duplicate event exits', 310, 140),
        ('<b>3 Features f1</b><br>question, table and text statistics', 560, 140),
        ('<b>4 Predictors</b><br>P(correct) per model<br>boosted trees / logistic, Platt-calibrated', 810, 140),
        ('<b>5 Policy</b><br>cheapest model with P ≥ 0.75, else Pro<br>skip models that cannot meet deadline or budget', 810, 300),
        ('<b>6 Reserve</b><br>worst-case cost in the ledger before calling', 560, 300),
        ('<b>7 Call model</b><br>Converse · temperature 0 · ≤ 512 output tokens', 310, 300),
        ('<b>8 Validate</b><br>schema · unit cue · one-step arithmetic support', 60, 300),
        ('<b>9 Settle and record</b><br>refund unused reservation<br>write result and terminal status', 60, 460),
    ]
    ids = [d.box(t, x, y, 220, 90, fill='#FFFFFF') for t, x, y in steps]
    for a, b in zip(ids, ids[1:]):
        d.edge(a, b)
    out = d.box('<b>Terminal status</b><br>answered · abstained (low confidence)<br>deadline · budget · failed', 310, 460, 260, 90, fill='#F2F3F3')
    d.edge(ids[-1], out)
    s3 = d.resource('S3<br>requests/ · results/', 'bucket', 1130, 110)
    tasks = d.resource('DynamoDB<br>Tasks table', 'table', 1130, 220)
    ledger = d.resource('DynamoDB<br>Ledger table', 'table', 1130, 330)
    bedrock = d.service('Amazon Bedrock<br>Nova models', 'bedrock', 1128, 440, 50)
    cw = d.service('CloudWatch<br>EMF BudgetRemainingFraction', 'cloudwatch_2', 1128, 540, 50)
    d.edge(ids[0], s3, '', dashed=True, exit=(0.5, 0), entry=(0, 0.5), points=[(170, 120), (1100, 120), (1100, 132)])
    d.edge(ids[1], tasks, '', dashed=True, exit=(1, 0.2), entry=(0, 0.5), points=[(540, 158), (540, 128), (1095, 128), (1095, 242)])
    d.edge(ids[5], ledger, '', dashed=True, exit=(0.5, 1), entry=(0, 0.5), points=[(670, 420), (1090, 420), (1090, 352)])
    d.edge(ids[6], bedrock, '', dashed=True, exit=(0.5, 1), entry=(0, 0.5), points=[(420, 430), (1085, 430), (1085, 465)])
    d.edge(ids[8], cw, '', dashed=True, exit=(0.5, 1), entry=(0, 0.5), points=[(170, 590), (1100, 590), (1100, 565)])
    d.note('Dashed lines: AWS calls made at that step.', 620, 470, 300, 20)
    d.write()


def ledger_idempotency():
    d = Diagram('04-budget-ledger-idempotency', 'Budget ledger and idempotency (DynamoDB conditional writes)',
                'Duplicate submissions, duplicate events and concurrent budget races are resolved by DynamoDB '
                'conditions, never by in-memory state.', 1240, 700)
    submit = d.resource('<b>Submit</b> λ', 'lambda_function', 40, 120)
    route = d.resource('<b>Route</b> λ', 'lambda_function', 40, 330)
    sfn = d.service('Step Functions<br>Catch', 'step_functions', 40, 545, 48)
    q1 = d.diamond('PutItem<br>IF attribute_not_exists(tkey)', 190, 100, 200, 90)
    ok1 = d.box('<b>202</b> accepted<br>execution started', 470, 95, 170, 45, fill='#FFFFFF')
    no1 = d.box('<b>409</b> duplicate request<br>(no second execution)', 470, 155, 170, 45, fill='#FFFFFF')
    d.edge(submit, q1, exit=(1, 0.5), entry=(0, 0.5))
    d.edge(q1, ok1, 'new', exit=(1, 0.3), entry=(0, 0.5))
    d.edge(q1, no1, 'exists', exit=(1, 0.7), entry=(0, 0.5))
    q2 = d.diamond('UpdateItem claim<br>IF queued OR lease expired', 190, 250, 200, 90)
    no2 = d.box('Duplicate or concurrent event<br>exits without calling a model', 470, 270, 190, 50, fill='#FFFFFF')
    q3 = d.diamond('UpdateItem reserve<br>SET available = available − :a<br>IF available ≥ :a', 190, 380, 200, 110)
    no3 = d.box('<b>budget</b> status<br>no model call is made', 470, 410, 170, 50, fill='#FFFFFF')
    call = d.box('<b>Call model</b><br>Bedrock Converse', 470, 490, 170, 50, fill='#FFFFFF')
    settle = d.box('<b>Settle</b><br>refund reserved − actual<br>write result (once)', 720, 490, 190, 60, fill='#FFFFFF')
    d.edge(route, q2, exit=(1, 0.3), entry=(0, 0.5))
    d.edge(q2, no2, 'condition fails', exit=(1, 0.5), entry=(0, 0.5))
    d.edge(q2, q3, 'claimed')
    d.edge(q3, no3, 'insufficient', exit=(1, 0.5), entry=(0, 0.5))
    d.edge(q3, call, 'reserved', exit=(0.5, 1), entry=(0, 0.5), points=[(290, 515)])
    d.edge(call, settle)
    q4 = d.diamond('updateItem status = failed<br>IF attribute_not_exists(result_json)', 190, 560, 220, 100)
    d.edge(sfn, q4, 'any error', exit=(1, 0.5), entry=(0, 0.5))
    d.note('A late failure never overwrites a recorded result.', 430, 595, 260, 30)
    tasks = d.resource('<b>Tasks table</b><br>task status · lease · result', 'table', 1000, 150)
    ledger = d.resource('<b>Ledger table</b><br>available · reserved · spent', 'table', 1000, 400)
    cw = d.service('CloudWatch alarm<br>BudgetRemainingFraction &lt; 0.2', 'cloudwatch_2', 1000, 560, 48)
    d.edge(ok1, tasks, '', dashed=True, exit=(1, 0.5), entry=(0, 0.3))
    d.edge(no2, tasks, '', dashed=True, exit=(1, 0.5), entry=(0, 0.7))
    d.edge(no3, ledger, '', dashed=True, exit=(1, 0.5), entry=(0, 0.3))
    d.edge(settle, ledger, '', dashed=True, exit=(1, 0.3), entry=(0, 0.7))
    d.edge(settle, cw, 'EMF metric', dashed=True, exit=(0.5, 1), entry=(0, 0.5), points=[(815, 584)])
    d.write()


def security_observability():
    d = Diagram('05-security-observability', 'Security and observability',
                'Least-privilege roles, a private bucket, redacted logs and alarms. Each control was checked live in '
                'staging (runs/07-aws).', 1280, 640)
    d.group('Identity and access', 'generic', 20, 80, 400, 530)
    d.service('AWS IAM', 'identity_and_access_management', 40, 120, 48)
    d.note('<b>API:</b> AWS_IAM authorizer on every route. Unsigned or wrongly signed calls → 403 (checked live).', 110, 120, 290, 60)
    d.resource('', 'role', 40, 210, 40)
    d.note('<b>One execution role per function</b><br>'
           'Submit: dynamodb:PutItem/GetItem (Tasks) · s3:PutObject requests/* · states:StartExecution<br>'
           'Status: dynamodb:GetItem (Tasks)<br>'
           'Route: Tasks/Ledger Get/Update(/Put) · s3:GetObject requests/* · s3:PutObject results/* · '
           'bedrock:InvokeModel on the three Nova profiles only', 100, 200, 300, 170)
    d.resource('', 'permissions', 40, 400, 40)
    d.note('<b>Promotion gate</b> (deploy.check_promotion): stage must be staging unless every held-out check passes '
           'and the policy sha equals the held-out seal.', 100, 395, 300, 80)
    d.group('Data protection', 'generic', 440, 80, 380, 530)
    d.resource('S3 data bucket', 'bucket', 470, 120, 48)
    d.note('Block Public Access (all four) · SSE-S3 (AES256) · BucketOwnerEnforced · TLS-only bucket policy '
           '(deny aws:SecureTransport = false) · lifecycle expiry', 540, 120, 260, 100)
    d.resource('DynamoDB tables', 'table', 470, 270, 48)
    d.note('On-demand billing · conditional writes only · tagged project / stage', 540, 275, 260, 50)
    d.service('Amazon Bedrock', 'bedrock', 470, 380, 48)
    d.note('Financial text is untrusted input: parsed, never executed. Requests use exact keys and size limits. '
           'No credentials or secrets in code or logs.', 540, 380, 260, 80)
    d.group('Observability', 'generic', 840, 80, 420, 530)
    d.service('Amazon CloudWatch', 'cloudwatch_2', 870, 120, 48)
    d.resource('', 'logs', 870, 220, 40)
    d.note('<b>Logs:</b> one log group per function, 7-day retention. JSON lines with ids, model, status, tokens and '
           'cost; question and answer text excluded (0 matches in the live scan).', 930, 210, 310, 90)
    d.resource('', 'alarm', 870, 330, 40)
    d.note('<b>Alarms</b><br>RouteErrors: AWS/Lambda Errors ≥ 1<br>ExecutionsFailed: AWS/States ≥ 1<br>'
           'BudgetRemainingFraction &lt; 0.2: AgentRoute EMF metric<br>All three reached ALARM in the ops check.', 930, 320, 310, 100)
    d.note('<b>Evidence</b> (account id masked): preflight, smoke, security, ops, rollback and teardown JSON in runs/07-aws/.', 870, 450, 370, 50)
    d.write()


def deploy_lifecycle():
    d = Diagram('06-deploy-verify-teardown', 'Deploy, verify and tear down (AWS SAM)',
                'One approved staging run: build, deploy, five live checks, then a teardown that measures leftovers.', 1320, 620)
    d.group('Local workstation', 'local', 20, 80, 330, 500)
    dev = d.resource('Developer', 'client', 60, 115, 40, side='right')
    build = d.box('<b>build_bundle</b><br>uv wheels for aarch64 (manylinux_2_28)<br>library tests/ excluded · 214 MB (&lt; 250 MB)', 40, 190, 290, 80, fill='#FFFFFF')
    gate = d.box('<b>check_promotion</b><br>staging only unless held-out checks pass and the policy matches the seal', 40, 300, 290, 70, fill='#FFFFFF')
    sam = d.box('<b>AWS SAM CLI</b><br>sam deploy --resolve-s3<br>template: infra/template.json', 40, 410, 290, 70, fill='#FFFFFF')
    d.edge(dev, build, exit=(0.5, 1), entry=(0.07, 0))
    d.edge(build, gate)
    d.edge(gate, sam)
    d.group('AWS Cloud', 'cloud', 390, 80, 910, 500)
    d.group('Region us-east-2', 'region', 410, 120, 870, 440)
    art = d.resource('SAM-managed bucket<br>(deployment artifacts)', 'bucket', 470, 180, 44)
    cfn = d.service('<b>CloudFormation</b><br>stack agentroute-staging', 'cloudformation', 470, 418, 56)
    d.edge(sam, art, 'upload package', exit=(1, 0.15), entry=(0, 0.5), points=[(370, 420), (370, 202)])
    d.edge(sam, cfn, 'create / update', exit=(1, 0.55), entry=(0, 0.5))
    stack = d.group('Stack resources', 'generic', 620, 150, 290, 260)
    icons = [('api_gateway', 'API'), ('lambda', '3 functions'), ('step_functions', 'workflow'), ('dynamodb', '2 tables'),
             ('s3', 'bucket'), ('cloudwatch_2', 'logs, alarms')]
    for k, (icon, lab) in enumerate(icons):
        d.service(lab, icon, 650 + (k % 3) * 90, 190 + (k // 3) * 110, 44)
    d.edge(cfn, stack, 'provisions', exit=(1, 0.3), entry=(0.3, 1), points=[(707, 435)])
    checks = ['<b>preflight</b><br>identity, Region, model access',
              '<b>smoke</b><br>10 tasks terminal · parity Δ 0.0',
              '<b>security</b><br>403 unsigned · private bucket · log scan',
              '<b>ops</b><br>deadline · fault injection · alarms',
              '<b>rollback</b><br>UPDATE_ROLLBACK_COMPLETE, then served',
              '<b>teardown</b><br>stack + SAM bucket deleted · leftovers scan: clean']
    prev = None
    for k, c in enumerate(checks):
        b = d.box(c, 960, 140 + k * 68, 290, 56, fill='#FFFFFF')
        d.badge(k + 1, 945, 133 + k * 68)
        if prev:
            d.edge(prev, b)
        prev = b
    d.edge(cfn, prev, 'delete stack', dashed=True, exit=(1, 0.8), entry=(0, 0.5), points=[(600, 463), (600, 508)])
    d.write()


def data_collection():
    d = Diagram('07-data-collection-billing', 'Data collection and billing reconciliation (03, 06)',
                'Every Bedrock call is reserved, journaled and costed locally; Cost Explorer usage is reconciled '
                'separately from the estimates.', 1300, 600)
    d.group('Local workstation', 'local', 20, 80, 560, 490)
    plan = d.box('<b>1 Dry run</b><br>task count × models · price snapshot<br>upper bound vs approved ceiling', 50, 125, 240, 70, fill='#FFFFFF')
    reserve = d.box('<b>2 Reserve</b><br>worst-case cost per attempt<br>stop on unknown price or unresolved charge', 50, 225, 240, 70, fill='#FFFFFF')
    journal = d.box('<b>4 Journal</b><br>fsync before and after each call<br>resume never rebills a completed call', 50, 325, 240, 70, fill='#FFFFFF')
    grade = d.box('<b>5 Grade and record</b><br>attempts.jsonl · tasks.jsonl<br>tokens, latency, outcome, est. USD', 50, 435, 240, 70, fill='#FFFFFF')
    recon = d.box('<b>7 Reconcile</b><br>logged tokens (tasks.jsonl) vs billed usage<br>estimates kept separate from billing', 320, 125, 230, 70, fill='#FFFFFF')
    d.edge(plan, reserve)
    d.edge(reserve, journal)
    d.edge(journal, grade)
    d.group('AWS Cloud', 'cloud', 640, 80, 640, 490)
    d.group('Region us-east-2', 'region', 660, 120, 380, 360)
    bedrock = d.service('<b>3 Amazon Bedrock</b> (Converse)<br>us.amazon.nova-micro / lite / pro<br>cross-Region inference profiles (US)', 'bedrock', 800, 290, 64)
    ce = d.service('<b>6 Cost Explorer</b><br>GetCostAndUsage<br>daily, by usage type', 'cost_explorer', 1130, 135, 56)
    d.edge(reserve, bedrock, 'call', exit=(1, 0.5), entry=(0, 0.3), points=[(600, 260), (600, 309)])
    d.edge(bedrock, journal, 'response + token usage', exit=(0, 0.7), entry=(1, 0.5), points=[(620, 335), (620, 360)])
    d.edge(ce, recon, 'billed usage and cost', dashed=True, exit=(0, 0.5), entry=(1, 0.5))
    d.note('Matrix: train 1,000 and validation 500 (03), held-out 500 (06), × 3 models. '
           'Estimated spend for every experiment: about $2.66 at list price.', 660, 495, 600, 40)
    d.write()


if __name__ == '__main__':
    for fn in (system_overview, request_path, routing_decision, ledger_idempotency, security_observability,
               deploy_lifecycle, data_collection):
        fn()
    print('wrote', sorted(p.name for p in OUT.glob('*.drawio')))
