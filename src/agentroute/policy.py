"""Routing policy families (05). A policy sees the request, pre-call probabilities and model responses only.

The same `Policy.run` drives offline replay (stored 03 responses) and the live executor (route.Router).
"""
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .features import FEATURE_VERSION
from .validator import VALIDATOR_VERSION, agree, candidates as op_candidates, context_numbers, verdict

POLICY_VERSION = '05.1'
FAMILIES = ('single', 'rule', 'cascade', 'agree', 'learned', 'learned_cascade')  # also the simplicity order
TAUS = tuple(round(0.30 + 0.05 * i, 2) for i in range(11))
_RULE_CUE = re.compile(r'percent|%|change|increase|decrease|growth', re.I)


class Skip(Exception):
    """A model could not be called (budget or deadline). `reason` is 'budget' or 'deadline'."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


class Uncertain(Exception):
    """A call may have been billed but its outcome is unknown: stop, never escalate."""


@dataclass
class Decision:
    final_model: object
    text: object
    calls: list
    status: str
    low_confidence: bool
    skipped: object = None
    trace: list = field(default_factory=list)


@dataclass(frozen=True)
class Policy:
    family: str
    models: tuple                 # model IDs, cheapest first
    order: tuple = ()             # cascade / single: indices into models
    tau: object = None            # learned families
    pair: tuple = ()              # agree
    fallback: tuple = ()          # agree: ('call', i) or ('member', i)

    @property
    def name(self):
        roles = self.models
        if self.family == 'single':
            return f'single({roles[self.order[0]]})'
        if self.family == 'rule':
            return 'rule(percent/change->premium, else mid)'
        if self.family == 'cascade':
            return 'cascade(' + '>'.join(roles[i] for i in self.order) + ')'
        if self.family == 'agree':
            kind, i = self.fallback
            return f'agree({roles[self.pair[0]]}+{roles[self.pair[1]]}, else {kind} {roles[i]})'
        return f'{self.family}({self.tau:.2f})'

    def params(self):
        return {'family': self.family, 'models': list(self.models), 'order': list(self.order), 'tau': self.tau,
                'pair': list(self.pair), 'fallback': list(self.fallback)}

    @classmethod
    def from_params(cls, p):
        return cls(p['family'], tuple(p['models']), tuple(p['order']), p['tau'], tuple(p['pair']),
                   tuple(p['fallback']))

    def _start(self, p):
        return next((i for i, m in enumerate(self.models) if p.get(m, 0.0) >= self.tau), len(self.models) - 1)

    def run(self, request, p, call):
        """call(model_id) -> response text, or raises Skip / Uncertain."""
        cands = op_candidates(context_numbers(request))
        got, calls, trace = {}, [], []

        def ask(i):
            text = call(self.models[i])
            calls.append(self.models[i])
            got[i] = text
            v = verdict(request, text, cands)
            trace.append({'model': self.models[i], **{k: v[k] for k in ('schema', 'unit_cue', 'support', 'accepted')}})
            return v

        final, skipped = None, None
        try:
            if self.family in ('single', 'learned', 'rule'):
                if self.family == 'single':
                    final = self.order[0]
                elif self.family == 'learned':
                    final = self._start(p)
                else:
                    final = 2 if _RULE_CUE.search(request['question']) else 1
                ask(final)
            elif self.family in ('cascade', 'learned_cascade'):
                seq = self.order if self.family == 'cascade' else range(self._start(p), len(self.models))
                for i in seq:  # the last response asked is the answer, also when a later call is skipped
                    final = None
                    accepted = ask(i)['accepted']
                    final = i
                    if accepted:
                        break
            elif self.family == 'agree':
                a, b = self.pair
                ask(a)
                final = a
                ask(b)
                if agree(got[a], got[b]):
                    final = a
                else:
                    kind, j = self.fallback
                    final = j if kind == 'member' else final
                    if kind == 'call':
                        ask(j)
                        final = j
            else:
                raise ValueError(f'unknown family {self.family}')
        except Skip as exc:
            skipped = exc.reason
            if not got:
                return Decision(None, None, calls, exc.reason, False, exc.reason, trace)
            final = final if final in got else list(got)[-1]
        except Uncertain:
            return Decision(None, None, calls, 'uncertain', False, None, trace)
        v = next(t for t in reversed(trace) if t['model'] == self.models[final])
        status = 'answered' if v['schema'] == 'ok' else 'abstained'
        return Decision(self.models[final], got[final], calls, status, not v['accepted'], skipped, trace)


def candidates(models):
    """Every candidate policy compared in 05 (fixed before looking at validation)."""
    out = [Policy('single', models, order=(i,)) for i in range(3)]
    out.append(Policy('rule', models))
    out += [Policy('cascade', models, order=o) for o in ((0, 1, 2), (1, 2), (0, 2))]
    out += [Policy('agree', models, pair=(0, 1), fallback=('call', 2)),
            Policy('agree', models, pair=(0, 1), fallback=('member', 1)),
            Policy('agree', models, pair=(1, 2), fallback=('member', 2))]
    out += [Policy('learned', models, tau=t) for t in TAUS]
    out += [Policy('learned_cascade', models, tau=t) for t in TAUS]
    return out


FROZEN_PROMPT, FROZEN_GRADER = 'v1', '02.2'  # versions behind the 05 selection outcomes


class FrozenPolicyError(Exception):
    pass


def load_frozen(path):
    """A frozen policy.json whose sha256 matches its content and whose versions match this code."""
    try:
        body = json.loads(Path(path).read_bytes())
    except (OSError, ValueError) as exc:
        raise FrozenPolicyError(f'policy: cannot read {path}: {exc}') from None
    sha = body.pop('sha256', None)
    if sha != hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest():
        raise FrozenPolicyError('policy.json sha256 does not match its content (changed after freezing?)')
    want = {'policy_version': POLICY_VERSION, 'validator_version': VALIDATOR_VERSION,
            'feature_version': FEATURE_VERSION}
    for key, value in want.items():
        if body.get(key) != value:
            raise FrozenPolicyError(f'policy.json {key} is {body.get(key)!r}; this code is {value!r}')
    from .grader import GRADER_VERSION
    from .prompt import PROMPT_VERSION
    from .train import ARTIFACT_VERSION
    if (body.get('artifact') or {}).get('version') != ARTIFACT_VERSION:
        raise FrozenPolicyError(f"policy.json artifact version is {(body.get('artifact') or {}).get('version')!r}; "
                                f'this code is {ARTIFACT_VERSION!r}')
    # the policy was selected on outcomes from prompt v1 graded by 02.2 (spec 06); held-out must use the same
    for name, code, frozen in (('prompt', PROMPT_VERSION, FROZEN_PROMPT), ('grader', GRADER_VERSION, FROZEN_GRADER)):
        if code != frozen:
            raise FrozenPolicyError(f'this code has {name} {code!r}; the frozen policy needs {frozen!r}')
    body['sha256'] = sha
    return body
