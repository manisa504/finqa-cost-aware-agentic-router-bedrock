"""Parse, validate and project FinQA records.

Inference requests are built by explicit allowlist, never by deleting known
label fields, so a field added upstream can never leak into a request.
Source text is untrusted: diagnostics never echo it, only a sanitized ID.
"""
import json
import math

# Fields of one inference request, in serialization order. `id` is a join key only.
REQUEST_FIELDS = ('id', 'question', 'pre_text', 'table', 'post_text')
# The only fields a later model prompt may contain: the question and report context.
REQUEST_PROMPT_FIELDS = ('question', 'pre_text', 'table', 'post_text')
# Grading keys, kept in a separate file and never shown to the router or a model.
LABEL_FIELDS = ('id', 'answer', 'exe_ans', 'program')

MAX_ID_CHARS = 80


class InputError(Exception):
    """The input cannot be prepared. `errors` holds one-line diagnostics."""

    def __init__(self, errors):
        super().__init__('; '.join(errors))
        self.errors = list(errors)


class _DuplicateKey(ValueError):
    pass


class _NonFinite(ValueError):
    pass


def _reject_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKey()
        obj[key] = value
    return obj


def _reject_constant(_name):
    raise _NonFinite()


def load_records(raw):
    """Decode JSON bytes. Rejects bad UTF-8, duplicate keys and NaN/Infinity."""
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        raise InputError(['input: not valid UTF-8']) from None
    try:
        return json.loads(text, object_pairs_hook=_reject_duplicate_keys,
                          parse_constant=_reject_constant)
    except _DuplicateKey:
        raise InputError(['input: duplicate JSON key in an object']) from None
    except _NonFinite:
        raise InputError(['input: non-finite number (NaN/Infinity) is not valid JSON']) from None
    except json.JSONDecodeError as exc:
        raise InputError([f'input: invalid JSON at line {exc.lineno} column {exc.colno}']) from None
    except RecursionError:
        raise InputError(['input: invalid JSON, nesting too deep']) from None


def display_id(value):
    """A safe, single-line, truncated rendering of a record ID for diagnostics.

    Every non-printable character becomes '?', including Unicode line breaks
    (U+2028, U+2029, U+0085) that would otherwise split a diagnostic line.
    """
    if not isinstance(value, str) or not value:
        return '<missing>'
    shown = ''.join(ch if ch.isprintable() else '?' for ch in value)
    return shown if len(shown) <= MAX_ID_CHARS else shown[:MAX_ID_CHARS] + '...'


def _is_str_list(value):
    return isinstance(value, list) and all(isinstance(x, str) for x in value)


def record_errors(rec):
    """Rule violations for one record (no index or ID prefix); empty means valid."""
    if not isinstance(rec, dict):
        return ['record must be an object']
    errors = []
    rid = rec.get('id')
    if not isinstance(rid, str) or not rid.strip():
        errors.append('missing or empty id')
    elif not rid.isprintable():
        errors.append('id contains non-printable characters')
    elif rid != rid.strip():
        errors.append('id has leading or trailing whitespace')

    qa = rec.get('qa')
    if not isinstance(qa, dict):
        errors.append('missing qa object')
    else:
        question = qa.get('question')
        if not isinstance(question, str):
            errors.append('missing question (qa.question must be a string)')
        elif not question.strip():
            errors.append('empty question')
        for field in LABEL_FIELDS[1:]:
            if field not in qa:
                errors.append(f'missing label field qa.{field}')

    for field in ('pre_text', 'post_text'):
        if field not in rec:
            errors.append(f'missing {field}')
        elif not _is_str_list(rec[field]):
            errors.append(f'{field} must be a list of strings')

    if 'table' not in rec:
        errors.append('missing table')
    else:
        table = rec['table']
        if not isinstance(table, list) or not table:
            errors.append('empty table (must be a non-empty list of rows)')
        elif not all(isinstance(row, list) and row for row in table):
            errors.append('table rows must be non-empty lists')
        elif not all(_is_str_list(row) for row in table):
            errors.append('table cells must be strings')
    return errors


def validate_records(records):
    """Return every diagnostic for the whole input; an empty list means valid."""
    if not isinstance(records, list):
        return ['input: top level must be a list of records']
    if not records:
        return ['input: no records']
    errors = []
    first_seen = {}
    for index, rec in enumerate(records):
        rid = rec.get('id') if isinstance(rec, dict) else None
        prefix = f'record {index} id={display_id(rid)}'
        errors.extend(f'{prefix}: {rule}' for rule in record_errors(rec))
        if isinstance(rid, str) and rid.strip():
            if rid in first_seen:
                errors.append(f'{prefix}: duplicate id (first at record {first_seen[rid]})')
            else:
                first_seen[rid] = index
    return errors


def project_request(rec):
    """Build an inference request by explicit field selection."""
    return {
        'id': rec['id'],
        'question': rec['qa']['question'],
        'pre_text': list(rec['pre_text']),
        'table': [list(row) for row in rec['table']],
        'post_text': list(rec['post_text']),
    }


def project_label(rec):
    """Build a grading key. Values and types are copied verbatim, never corrected."""
    qa = rec['qa']
    return {'id': rec['id'], 'answer': qa['answer'], 'exe_ans': qa['exe_ans'],
            'program': qa['program']}


def is_finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
