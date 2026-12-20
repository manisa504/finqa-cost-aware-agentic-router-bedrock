"""Validator v1: label-free checks of one model response against its request.

- schema: the response parses to a number or yes/no (ok), abstains, or is invalid.
- unit_cue: a question that asks for a percent expects unit percent or ratio.
- support: the answer equals a context number or one typed operation (+, -, x, /, % change) on two of them,
  allowing x100 or /100 scaling. Numbers are parsed with a regex; nothing is evaluated as code.
- agree: two responses give the same answer within tolerance and scale.
It never sees labels, programs or grades.
"""
import bisect
import re
from decimal import Decimal

from .grader import _NUMBER_TOKEN, UNITS, _decimals, _fallback_region, _half_unit, _is_abstain, _parse_json
from .grader import parse_number

VALIDATOR_VERSION = 'v1'
MAX_NUMBERS = 80
RELATIVE = 0.005
_PERCENT_CUE = re.compile(r'percent|%|percentage', re.I)
_YESNO = re.compile(r'^\s*(yes|no)\s*\.?\s*$', re.I)
_YESNO_LEAD = re.compile(r'[\s:=]*(yes|no)\b', re.I)


def parse_response(text):
    """{'kind': number|yesno|abstain|invalid, 'value': Decimal|None, 'yesno': str|None, 'unit': str|None, 'decimals'}."""
    out = {'kind': 'invalid', 'value': None, 'yesno': None, 'unit': None, 'decimals': 0}
    if text is None or _is_abstain(text):
        return dict(out, kind='abstain')
    obj = _parse_json(text)
    if obj is not None:
        answer = obj['answer']
        out['unit'] = obj.get('unit') if obj.get('unit') in UNITS else None
        if _is_abstain(answer):
            return dict(out, kind='abstain')
        if isinstance(answer, bool):
            return out
        if isinstance(answer, str) and _YESNO.match(answer):
            return dict(out, kind='yesno', yesno=answer.strip().strip('.').lower())
        raw = str(answer) if isinstance(answer, Decimal) else answer
    else:
        region = _fallback_region(text)
        tokens = _NUMBER_TOKEN.findall(region) or _NUMBER_TOKEN.findall(text)
        if not tokens:  # plain text: yes/no only as the whole reply or right after an "answer is" cue
            word = _YESNO_LEAD.match(region) if region is not text else _YESNO.match(text)
            return dict(out, kind='yesno', yesno=word.group(1).lower()) if word else out
        raw = tokens[0] if region is not text else tokens[-1]
    value = parse_number(raw) if isinstance(raw, str) else None
    if value is None or not value.is_finite():
        return out
    unit = out['unit']
    if unit is None and raw.strip().endswith('%'):
        unit = 'percent'
    return dict(out, kind='number', value=value, unit=unit, decimals=_decimals(raw))


def context_numbers(request):
    """Up to MAX_NUMBERS distinct numbers from the question, table and text, in reading order."""
    parts = [request['question'], *request['pre_text'], *(c for row in request['table'] for c in row),
             *request['post_text']]
    seen = []
    for part in parts:
        for token in _NUMBER_TOKEN.findall(part):
            value = parse_number(token)
            if value is not None and value.is_finite() and float(value) not in seen:
                seen.append(float(value))
                if len(seen) == MAX_NUMBERS:
                    return seen
    return seen


def candidates(numbers):
    """Sorted one-step results over the context numbers (floats; typed operations only)."""
    out = set(numbers)
    for i, a in enumerate(numbers):
        for j, b in enumerate(numbers):
            if i == j:
                continue
            out.update((a + b, a - b, a * b))
            if b:
                out.update((a / b, (a - b) / b))
    return sorted(out)


def _tolerance(value, decimals):
    return max(float(_half_unit(decimals)), RELATIVE * abs(value))


def _near(sorted_values, target, tol):
    i = bisect.bisect_left(sorted_values, target - tol)
    return i < len(sorted_values) and sorted_values[i] <= target + tol


def verdict(request, text, cands=None):
    """Label-free checks for one response. `cands` may be precomputed with candidates(context_numbers(request))."""
    parsed = parse_response(text)
    out = {'schema': 'ok' if parsed['kind'] in ('number', 'yesno') else parsed['kind'],
           'unit_cue': 'n.a.', 'support': 'n.a.', 'kind': parsed['kind'], 'unit': parsed['unit']}
    if parsed['kind'] == 'number':
        if _PERCENT_CUE.search(request['question']):
            out['unit_cue'] = 'inconsistent' if parsed['unit'] == 'number' else 'consistent'
        cands = candidates(context_numbers(request)) if cands is None else cands
        v = float(parsed['value'])
        tol = _tolerance(v, parsed['decimals'])
        hit = any(_near(cands, t, tol * s) for t, s in ((v, 1), (v / 100, 0.01), (v * 100, 100)))
        out['support'] = 'supported' if hit else 'unsupported'
    out['accepted'] = (out['schema'] == 'ok' and out['support'] != 'unsupported'
                       and out['unit_cue'] != 'inconsistent')
    return out


def agree(text_a, text_b):
    a, b = parse_response(text_a), parse_response(text_b)
    if a['kind'] == b['kind'] == 'yesno':
        return a['yesno'] == b['yesno']
    if a['kind'] != 'number' or b['kind'] != 'number':
        return False
    x, y = float(a['value']), float(b['value'])
    tol = max(_tolerance(x, a['decimals']), _tolerance(y, b['decimals']))
    return any(abs(x * s - y) <= tol * max(1, s) for s in (1, 100, 0.01))
