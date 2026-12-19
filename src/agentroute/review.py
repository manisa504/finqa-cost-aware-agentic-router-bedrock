"""Flag label-quality issues for human review. Nothing here rewrites a label."""
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .schema import is_finite_number

TOLERANCE = Decimal('0.00001')  # absolute, see specs/00-offline.md clarification 1
_PLAIN_NUMBER = re.compile(r'-?\d+(\.\d+)?')


def classify_answer(answer):
    """'plain' (bare decimal), 'percent' (ends with %) or 'other'."""
    if not isinstance(answer, str):
        return 'other'
    text = answer.strip()
    if _PLAIN_NUMBER.fullmatch(text):
        return 'plain'
    if text.endswith('%'):
        return 'percent'
    return 'other'


def answers_disagree(answer, exe_ans):
    """True when a plain numeric answer differs from exe_ans by more than TOLERANCE.

    A non-numeric exe_ans cannot confirm a numeric answer, so it counts as a disagreement.
    """
    if not is_finite_number(exe_ans):
        return True
    try:
        diff = Decimal(answer.strip()) - Decimal(str(exe_ans))
    except InvalidOperation:
        return True
    return abs(diff) > TOLERANCE


def rounding_explains(answer, exe_ans):
    """True when exe_ans rounded (half up) to the answer's decimal places equals the answer."""
    if not is_finite_number(exe_ans):
        return False
    try:
        stated = Decimal(answer.strip())
        return Decimal(str(exe_ans)).quantize(Decimal(1).scaleb(stated.as_tuple().exponent),
                                              rounding=ROUND_HALF_UP) == stated
    except (InvalidOperation, AttributeError):
        return False


def review_records(records):
    """Review queues by ID, in source order."""
    review = {'answer_exe_mismatch': [], 'non_numeric_review': [], 'unit_review': []}
    for rec in records:
        qa = rec['qa']
        kind = classify_answer(qa['answer'])
        if kind == 'percent':
            review['unit_review'].append(rec['id'])
        elif kind == 'other':
            review['non_numeric_review'].append(rec['id'])
        elif answers_disagree(qa['answer'], qa['exe_ans']):
            review['answer_exe_mismatch'].append(rec['id'])
    return review
