"""08: a three-minute demo of success, abstention and escalation from recorded runs. No model or AWS calls.

    python -m src.agentroute.demo            (adds question and answer text when local files are present)

Cases follow a fixed rule (the first by sorted id):
  1. success:    a held-out live request answered correctly by a cheap model (the frozen policy, measured);
  2. abstention: a held-out live request where the frozen policy abstained (measured);
  3. escalation: the frozen policy never escalated on held-out, so this replays the 05 cascade candidate
                 micro > lite > pro on recorded validation responses, labelled "not the frozen policy".
"""
import argparse
import json
import sys
from pathlib import Path

PRO = 'us.amazon.nova-pro-v1:0'
CASCADE = 'cascade(us.amazon.nova-micro-v1:0>us.amazon.nova-lite-v1:0>us.amazon.nova-pro-v1:0)'
NON_FROZEN = 'replayed on recorded validation responses: not the frozen policy'


def _short(model):
    return model.replace('us.amazon.', '').replace('-v1:0', '') if model else '-'


def _local_text(root):
    """Question text by task id and live answer text by request id, if the git-ignored local files exist."""
    questions, answers = {}, {}
    try:
        from .exclusions import load_split_context
        _, _, by_id = load_split_context(root / 'data' / 'finqa', root / 'data' / 'splits' / 'split_manifest.json')
        questions = {k: v['qa']['question'] for k, v in by_id.items()}
    except Exception:  # noqa: BLE001 - raw FinQA is optional for the demo
        pass
    rr = root / 'runs' / '06-heldout-live' / 'router_results.jsonl'
    if rr.exists():
        for line in rr.read_text(encoding='utf-8').splitlines():
            r = json.loads(line)
            answers[r['request_id']] = r.get('answer_text')
    return questions, answers


def _escalation(root, use_local):
    comp = json.loads((root / 'policies' / '05' / 'comparison.json').read_text())
    summary = next(c for c in comp if c['name'] == CASCADE)
    case = {'kind': 'escalation', 'label': NON_FROZEN, 'policy': CASCADE,
            'escalation_rate': summary['escalation_rate'], 'accuracy': summary['accuracy'],
            'cost_per_correct': summary['cost_per_correct']}
    if not use_local:
        return case
    from .policy import Policy
    from .replay import load_traces, replay
    trace, _ = load_traces(root / 'runs' / '03-dev-validation', root / 'data' / 'finqa',
                           root / 'data' / 'splits' / 'split_manifest.json', 'validation')
    models = ('us.amazon.nova-micro-v1:0', 'us.amazon.nova-lite-v1:0', PRO)
    result = replay(Policy('cascade', models, order=(0, 1, 2)), trace)
    row = next(r for r in sorted(result['rows'], key=lambda r: r['task_id']) if len(r['calls']) > 1)
    task = next(t for t in trace if t['task_id'] == row['task_id'])
    case.update({'task_id': row['task_id'], 'calls': row['calls'], 'final_model': row['final_model'],
                 'status': row['status'], 'correct': row['correct'], 'cost_usd': format(row['cost_usd'], 'f'),
                 'question': task['request']['question'],
                 'answers': {m: task['models'][m]['text'] for m in row['calls']}})
    return case


def cases(root, use_local=True):
    root = Path(root)
    live = [json.loads(x) for x in (root / 'runs' / '06-heldout-live' / 'live.jsonl').read_text().splitlines() if x]
    live.sort(key=lambda r: r['request_id'])
    questions, answers = _local_text(root) if use_local else ({}, {})
    out = []
    for kind, pick in (('success', lambda r: r['correct'] and r['final_model'] not in (None, PRO)),
                       ('abstention', lambda r: r['status'] == 'abstained')):
        r = next(x for x in live if pick(x))
        case = {'kind': kind, 'label': 'frozen policy learned(0.75), live on held-out (measured)',
                'task_id': r['request_id'], 'calls': r['calls'], 'final_model': r['final_model'],
                'status': r['status'], 'correct': r['correct'], 'cost_usd': r['cost_usd'],
                'latency_ms': r['latency_ms_measured'], 'low_confidence': r.get('low_confidence')}
        if r['request_id'] in questions:
            case['question'] = questions[r['request_id']]
        if r['request_id'] in answers:
            case['answers'] = {r['final_model']: answers[r['request_id']]}
        out.append(case)
    out.append(_escalation(root, use_local))
    return out


def show(cases):
    print('AgentRoute demo (about 3 minutes). Recorded runs only: no model or AWS calls.\n')
    print('Context: the frozen policy learned(0.75) was 2.1% cheaper per correct answer than Nova Pro on held-out')
    print('(the gate needed 30%) at the same accuracy, so the pre-registered verdict is FAILED: a negative result.\n')
    for i, c in enumerate(cases, 1):
        print(f'[{i}] {c["kind"].upper()}: {c["label"]}')
        if c.get('question'):
            print(f'    Question: {c["question"]}')
        if c.get('task_id'):
            print(f'    Task: {c["task_id"]}')
        if c.get('calls'):
            print(f'    Models called: {" > ".join(_short(m) for m in c["calls"])}; final {_short(c.get("final_model"))}; '
                  f'status {c["status"]}; correct {c["correct"]}; est. cost ${c["cost_usd"]}')
        for model, text in (c.get('answers') or {}).items():
            print(f'    {_short(model)} answered: {str(text)[:160]}')
        if c['kind'] == 'escalation':
            print(f'    The frozen policy never escalated on held-out (rate 0.0). This cascade escalates on '
                  f'{c["escalation_rate"]:.1%} of validation tasks (accuracy {c["accuracy"]:.3f}, '
                  f'cost per correct ${c["cost_per_correct"]}), {NON_FROZEN}.')
        if c['kind'] == 'abstention':
            print('    Abstentions count as incorrect in every accuracy figure.')
        print()


def main(argv=None):
    parser = argparse.ArgumentParser(prog='python -m src.agentroute.demo', description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--no-local', action='store_true', help='ids and fields only (no git-ignored text files)')
    args = parser.parse_args(argv)
    show(cases(args.root, use_local=not args.no_local))
    return 0


if __name__ == '__main__':
    sys.exit(main())
