"""Frozen grading rules (spec 02). Labels are only read, never corrected.

Gold value = exe_ans (executed program result); the rounded answer string is kept too.
The model declares a unit; both percent scales are accepted only when it does not.
Tolerance = half a unit of the answer string's last decimal place.
"""
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .schema import is_finite_number

GRADER_VERSION = '02.2'
UNITS = ('percent', 'ratio', 'number', 'none')
ABSTAIN_TOKENS = ('', 'abstain')
RELATIVE_LABEL_AGREEMENT = Decimal('0.01')  # gold vs answer string, for the ambiguity rule only

_NUMBER = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)')
_MAGNITUDE = re.compile(r'\s*(?:millions?|billions?|thousands?|mn|bn)\s*$', re.I)
_NUMBER_TOKEN = re.compile(r'\(?[-−+]?\$?\s?(?:\d[\d,]*(?:\.\d+)?|\.\d+)\)?(?:\s?%)?')
_YES_NO = re.compile(r'\b(yes|no)\b', re.I)
_ANSWER_CUE = re.compile(r'answer\s*(?:is|:|=)\s*', re.I)
_DECODER = json.JSONDecoder(parse_float=Decimal, parse_int=Decimal)


class AmbiguousLabel(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Gold:
    kind: str                    # 'number' | 'percent' | 'yesno'
    value: Decimal = None        # executed value (percentage number for percent golds)
    stated: Decimal = None       # number in the answer string, same scale as value
    tolerance: Decimal = None
    yesno: str = None


@dataclass(frozen=True)
class Grade:
    outcome: str                 # 'correct' | 'wrong' | 'abstain' | 'invalid'
    correct: bool
    strict_correct: bool
    parsed_answer: str = None
    declared_unit: str = None
    format: str = 'none'         # 'json' | 'fallback' | 'none'
    unit_mismatch: bool = False


def parse_number(text):
    """Parse one number written in a financial style; None if it is not exactly one number."""
    if not isinstance(text, str):
        return None
    s = text.strip().replace('−', '-')
    negative = False
    if s.startswith('(') and s.endswith(')'):
        negative, s = True, s[1:-1].strip()
    s = s.strip('()')
    s = _MAGNITUDE.sub('', s)
    s = s.replace('$', '').replace(',', '').replace(' ', '')
    if s.endswith('%'):
        s = s[:-1]
    if not _NUMBER.fullmatch(s):
        return None
    try:
        value = Decimal(s)
    except InvalidOperation:
        return None
    return -value if negative else value


def _decimals(number_text):
    cleaned = number_text.strip().rstrip('%').strip()
    match = re.search(r'\.(\d+)', cleaned)
    return len(match.group(1)) if match else 0


def _half_unit(decimals):
    return Decimal(5) * Decimal(10) ** -(decimals + 1)


def make_gold(answer, exe_ans):
    """Normalise one label. Raises AmbiguousLabel(reason) if it cannot be graded reliably."""
    if isinstance(exe_ans, str):
        if exe_ans.strip().lower() in ('yes', 'no'):
            return Gold(kind='yesno', yesno=exe_ans.strip().lower())
        raise AmbiguousLabel('exe_ans_not_numeric')
    if not is_finite_number(exe_ans):
        raise AmbiguousLabel('exe_ans_not_numeric')
    stated = parse_number(answer) if isinstance(answer, str) else None
    if stated is None:
        raise AmbiguousLabel('answer_not_numeric')
    tolerance = _half_unit(_decimals(answer))
    executed = Decimal(str(exe_ans))
    if answer.strip().endswith('%'):
        value = min((executed * 100, executed), key=lambda v: abs(v - stated))
        kind, reason = 'percent', 'percent_scale_inconsistent'
    else:
        value, kind, reason = executed, 'number', 'answer_exe_inconsistent'
    if abs(value - stated) > max(tolerance, RELATIVE_LABEL_AGREEMENT * abs(value)):
        raise AmbiguousLabel(reason)
    return Gold(kind=kind, value=value, stated=stated, tolerance=tolerance)


def _parse_json(text):
    """The first JSON object in the text that has an "answer" key (surrounding text is ignored)."""
    start = text.find('{')
    while start >= 0:
        try:
            obj, _ = _DECODER.raw_decode(text, start)
        except (ValueError, RecursionError):
            obj = None
        if isinstance(obj, dict) and 'answer' in obj:
            return obj
        start = text.find('{', start + 1)
    return None


def _fallback_region(text):
    """Text after the last 'answer is/:/=' cue, or the whole text if there is no cue."""
    cues = list(_ANSWER_CUE.finditer(text))
    return text[cues[-1].end():] if cues else text


def _is_abstain(value):
    return value is None or (isinstance(value, str) and value.strip().lower() in ABSTAIN_TOKENS)


def _close(prediction, gold):
    if prediction != 0 and gold.value != 0 and (prediction < 0) != (gold.value < 0):
        return False
    return any(abs(prediction - target) <= gold.tolerance for target in (gold.value, gold.stated))


def _grade_yesno(gold, answer, fmt, unit):
    if isinstance(answer, bool):
        said = 'yes' if answer else 'no'
    elif isinstance(answer, str):
        found = {m.lower() for m in _YES_NO.findall(answer)}
        said = found.pop() if len(found) == 1 else None
    else:
        said = None
    if said is None:
        return Grade('invalid', False, False, None, unit, fmt)
    ok = said == gold.yesno
    return Grade('correct' if ok else 'wrong', ok, ok, said, unit, fmt)


def _grade_number(gold, raw, fmt, unit):
    if isinstance(raw, bool):
        return Grade('invalid', False, False, None, unit, fmt)
    if isinstance(raw, Decimal):
        number, text = raw, str(raw)
    else:
        number, text = parse_number(raw), raw
    if number is None or not number.is_finite():
        return Grade('invalid', False, False, None, unit, fmt)
    if unit is None and text.strip().endswith('%'):
        unit = 'percent'
    as_written = _close(number, gold)
    mismatch = False
    if gold.kind == 'percent':
        if unit == 'ratio':
            correct = _close(number * 100, gold)
        elif unit is None:
            correct = as_written or _close(number * 100, gold)
        else:
            correct = as_written
        strict = as_written and unit != 'ratio'
    else:
        mismatch = unit in ('percent', 'ratio')
        correct = as_written
        strict = as_written and not mismatch
    return Grade('correct' if correct else 'wrong', correct, strict, str(number), unit, fmt, mismatch)


def grade(gold, text):
    """Grade one model response against a Gold."""
    if text is None or _is_abstain(text):
        return Grade('abstain', False, False)
    obj = _parse_json(text)
    if obj is not None:
        fmt, answer = 'json', obj['answer']
        unit = obj.get('unit') if obj.get('unit') in UNITS else None
        if unit == 'none' and gold.kind != 'yesno':
            unit = None
        if _is_abstain(answer):
            return Grade('abstain', False, False, None, unit, fmt)
    else:
        fmt, unit = 'fallback', None
        region = _fallback_region(text)
        if gold.kind == 'yesno':
            answer = region if _YES_NO.search(region) else text
        else:
            after_cue = _NUMBER_TOKEN.findall(region) if region is not text else []
            tokens = _NUMBER_TOKEN.findall(text)
            if not tokens:
                return Grade('invalid', False, False, None, None, fmt)
            answer = after_cue[0] if after_cue else tokens[-1]
    if gold.kind == 'yesno':
        return _grade_yesno(gold, answer, fmt, unit)
    return _grade_number(gold, answer, fmt, unit)
