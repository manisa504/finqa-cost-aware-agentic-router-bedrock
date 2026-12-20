"""Pre-call features f1: computed only from the projected request text (question, pre_text, table, post_text).

Never uses the id, filename, company, year, labels, programs, model outputs, usage or latency.
"""
import hashlib
import json
import re

from .prompt import build_prompt

FEATURE_VERSION = 'f1'

_KEYWORDS = (
    ('kw_percent', re.compile(r'percent|%', re.I)),
    ('kw_change', re.compile(r'change|increase|decrease|growth|grew|decline', re.I)),
    ('kw_ratio', re.compile(r'ratio', re.I)),
    ('kw_average', re.compile(r'average|mean', re.I)),
    ('kw_total', re.compile(r'total|sum|combined', re.I)),
    ('kw_difference', re.compile(r'difference|differ', re.I)),
    ('kw_portion', re.compile(r'portion|share|proportion|fraction', re.I)),
)
_FIRST = ('what', 'how', 'is', 'did')
_NUMBER = re.compile(r'\d[\d,]*(?:\.\d+)?')
_YEAR = re.compile(r'\b(?:19|20)\d{2}\b')
_SENTENCE = re.compile(r'[.!?](?:\s|$)')

FEATURE_GROUPS = {
    'question': ('q_chars', 'q_words', 'q_numbers', 'q_years', *(k for k, _ in _KEYWORDS),
                 *(f'first_{w}' for w in _FIRST), 'first_other'),
    'table': ('table_rows', 'table_cols', 'table_cells', 'table_numeric_frac', 'table_numbers'),
    'text': ('text_chars', 'text_sentences', 'prompt_chars'),
}
FEATURE_NAMES = tuple(n for group in FEATURE_GROUPS.values() for n in group)


def _is_number(cell):
    s = cell.replace('$', '').replace(',', '').replace('%', '').replace('(', '').replace(')', '').strip()
    s = s.lstrip('-').strip()
    return bool(s) and re.fullmatch(r'\d+(?:\.\d+)?', s) is not None


def extract(request):
    """Ordered {name: number} for one projected request."""
    question = request['question']
    table = request['table']
    text = ' '.join(request['pre_text'] + request['post_text'])
    words = question.split()
    first = words[0].lower().strip('?,.') if words else ''
    cells = [c for row in table for c in row]
    out = {
        'q_chars': len(question),
        'q_words': len(words),
        'q_numbers': len(_NUMBER.findall(question)),
        'q_years': len(_YEAR.findall(question)),
    }
    for name, pattern in _KEYWORDS:
        out[name] = int(bool(pattern.search(question)))
    for w in _FIRST:
        out[f'first_{w}'] = int(first == w)
    out['first_other'] = int(first not in _FIRST)
    out.update({
        'table_rows': len(table),
        'table_cols': max((len(r) for r in table), default=0),
        'table_cells': len(cells),
        'table_numeric_frac': (sum(_is_number(c) for c in cells) / len(cells)) if cells else 0.0,
        'table_numbers': sum(len(_NUMBER.findall(c)) for c in cells),
        'text_chars': len(text),
        'text_sentences': len(_SENTENCE.findall(text)),
        'prompt_chars': len(build_prompt(request)),
    })
    return {name: out[name] for name in FEATURE_NAMES}


def schema():
    names = list(FEATURE_NAMES)
    body = {'version': FEATURE_VERSION, 'names': names, 'groups': {k: list(v) for k, v in FEATURE_GROUPS.items()}}
    sha = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return dict(body, sha256=sha)
