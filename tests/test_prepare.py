"""00-A projection and 00-B leakage controls (library level)."""
import json
import unittest

from _support import preview_bytes, preview_records, to_bytes
from src.agentroute.prepare import prepare
from src.agentroute.schema import (
    InputError, LABEL_FIELDS, REQUEST_FIELDS, REQUEST_PROMPT_FIELDS,
)

SENTINEL = 'SENTINEL-7f3a9c-DO-NOT-LEAK'


def lines(blob):
    return [json.loads(x) for x in blob.decode('utf-8').splitlines()]


class ProjectionTests(unittest.TestCase):
    """00-A"""

    def setUp(self):
        self.source = preview_records()
        self.out = prepare(preview_bytes(), 'finqa_dev_preview.json')
        self.requests = lines(self.out.requests)
        self.labels = lines(self.out.labels)

    def test_counts_and_join(self):
        self.assertEqual(len(self.requests), 8)
        self.assertEqual(len(self.labels), 8)
        source_ids = [r['id'] for r in self.source]
        self.assertEqual([r['id'] for r in self.requests], source_ids)
        self.assertEqual([r['id'] for r in self.labels], source_ids)
        self.assertEqual(len(set(source_ids)), 8)

    def test_request_exact_keys(self):
        for req, src in zip(self.requests, self.source):
            self.assertEqual(list(req), list(REQUEST_FIELDS))
            self.assertEqual(req['question'], src['qa']['question'])
            for field in ('pre_text', 'table', 'post_text'):
                self.assertEqual(req[field], src[field])

    def test_label_values_and_types(self):
        for lab, src in zip(self.labels, self.source):
            self.assertEqual(list(lab), list(LABEL_FIELDS))
            for field in ('answer', 'exe_ans', 'program'):
                self.assertEqual(lab[field], src['qa'][field])
                self.assertIs(type(lab[field]), type(src['qa'][field]))
        by_id = {x['id']: x for x in self.labels}
        self.assertIs(type(by_id['PM/2017/page_38.pdf-1']['exe_ans']), int)
        self.assertEqual(by_id['V/2008/page_17.pdf-1']['answer'], '127.40')


class LeakageTests(unittest.TestCase):
    """00-B"""

    def test_sentinel_not_in_requests(self):
        records = preview_records()
        for rec in records:
            rec['gold_inds'] = {'text_1': SENTINEL}
            rec['model_input'] = [[SENTINEL, 0.9]]
            rec['filename'] = SENTINEL
            rec['extra_top_level'] = SENTINEL
            rec['qa']['gold_inds'] = {'table_2': SENTINEL}
            rec['qa']['metadata'] = {'nested': {'deep': [SENTINEL, {'k': SENTINEL}]}}
            rec['qa']['model_input'] = SENTINEL
        out = prepare(to_bytes(records), 'adversarial.json')
        self.assertNotIn(SENTINEL, out.requests.decode('utf-8'))
        self.assertNotIn(SENTINEL, out.labels.decode('utf-8'))
        self.assertNotIn(SENTINEL, out.summary.decode('utf-8'))
        for req in lines(out.requests):
            self.assertEqual(set(req), set(REQUEST_FIELDS))
        for lab in lines(out.labels):
            self.assertEqual(set(lab), set(LABEL_FIELDS))

    def test_rejects_non_string_text_and_cells(self):
        cases = {
            'pre_text int': lambda r: r.__setitem__('pre_text', ['ok', 7]),
            'post_text null': lambda r: r.__setitem__('post_text', [None]),
            'pre_text not list': lambda r: r.__setitem__('pre_text', 'flat string'),
            'table cell null': lambda r: r['table'][1].__setitem__(1, None),
            'table cell float': lambda r: r['table'][1].__setitem__(1, 1.5),
            'table row not list': lambda r: r['table'].__setitem__(1, 'row'),
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                records = preview_records()
                mutate(records[2])
                with self.assertRaises(InputError) as ctx:
                    prepare(to_bytes(records), 'bad.json')
                self.assertTrue(any('record 2 ' in e for e in ctx.exception.errors),
                                ctx.exception.errors)

    def test_prompt_fields_contract(self):
        self.assertEqual(REQUEST_PROMPT_FIELDS, ('question', 'pre_text', 'table', 'post_text'))
        self.assertNotIn('id', REQUEST_PROMPT_FIELDS)
        self.assertEqual(set(REQUEST_FIELDS) - set(REQUEST_PROMPT_FIELDS), {'id'})
        self.assertFalse(set(LABEL_FIELDS) & set(REQUEST_PROMPT_FIELDS))


if __name__ == '__main__':
    unittest.main()
