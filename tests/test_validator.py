"""05-A label-free validator: schema, unit cue, one-step typed arithmetic support, agreement."""
import unittest

from src.agentroute.validator import MAX_NUMBERS, agree, context_numbers, parse_response, verdict

REQ = {'id': 'x', 'question': 'What was the percent change in revenue from 2008 to 2009?',
       'pre_text': ['Revenue was $1,200 in 2008.'], 'post_text': [],
       'table': [['', '2009', '2008'], ['revenue', '1,500', '1,200'], ['costs', '(300)', '250']]}


class ParseTests(unittest.TestCase):

    def test_parse(self):
        self.assertEqual(parse_response('{"answer": 25, "unit": "percent"}')['kind'], 'number')
        self.assertEqual(parse_response('{"answer": null, "unit": "none"}')['kind'], 'abstain')
        self.assertEqual(parse_response(None)['kind'], 'abstain')
        self.assertEqual(parse_response('{"answer": "yes", "unit": "none"}')['kind'], 'yesno')
        self.assertEqual(parse_response('I cannot tell.')['kind'], 'invalid')
        self.assertEqual(parse_response('no idea')['kind'], 'invalid')          # prose is not an answer
        self.assertEqual(parse_response('The answer is: No.')['yesno'], 'no')
        fb = parse_response('The answer is 25.0%.')
        self.assertEqual((fb['kind'], str(fb['value']), fb['unit']), ('number', '25.0', 'percent'))
        self.assertEqual(parse_response('{"answer": "abc", "unit": "number"}')['kind'], 'invalid')


class VerdictTests(unittest.TestCase):

    def test_schema_and_unit_cue(self):
        self.assertEqual(verdict(REQ, 'not json at all')['schema'], 'invalid')
        self.assertEqual(verdict(REQ, '{"answer": null, "unit": "none"}')['schema'], 'abstain')
        self.assertEqual(verdict(REQ, '{"answer": 25, "unit": "number"}')['unit_cue'], 'inconsistent')
        self.assertEqual(verdict(REQ, '{"answer": 0.25, "unit": "ratio"}')['unit_cue'], 'consistent')
        plain = dict(REQ, question='What were total revenues in 2009?')
        self.assertEqual(verdict(plain, '{"answer": 1500, "unit": "number"}')['unit_cue'], 'n.a.')

    def test_support(self):
        cases = {
            '{"answer": 25, "unit": "percent"}': 'supported',     # (1500-1200)/1200 x 100
            '{"answer": 0.25, "unit": "ratio"}': 'supported',     # (1500-1200)/1200
            '{"answer": 2700, "unit": "number"}': 'supported',    # 1500+1200
            '{"answer": 1500, "unit": "number"}': 'supported',    # identity
            '{"answer": -300, "unit": "number"}': 'supported',    # (300) is negative
            '{"answer": 123.456, "unit": "number"}': 'unsupported',
        }
        for text, want in cases.items():
            with self.subTest(text):
                self.assertEqual(verdict(REQ, text)['support'], want)
        self.assertTrue(verdict(REQ, '{"answer": 25, "unit": "percent"}')['accepted'])
        self.assertFalse(verdict(REQ, '{"answer": 123.456, "unit": "number"}')['accepted'])
        self.assertFalse(verdict(REQ, '{"answer": 25, "unit": "number"}')['accepted'])  # unit inconsistent
        yes = dict(REQ, question='Did revenue increase?')
        self.assertTrue(verdict(yes, '{"answer": "yes", "unit": "none"}')['accepted'])

    def test_number_cap_and_no_eval(self):
        big = dict(REQ, pre_text=[' '.join(str(i) for i in range(1000, 1500))], table=[['__import__("os")', '1']])
        self.assertLessEqual(len(context_numbers(big)), MAX_NUMBERS)
        self.assertEqual(verdict(big, '{"answer": -99999999, "unit": "number"}')['support'], 'unsupported')  # no op on 1000..1079 gives it

    def test_agree(self):
        self.assertTrue(agree('{"answer": 25, "unit": "percent"}', '{"answer": 0.25, "unit": "ratio"}'))
        self.assertTrue(agree('{"answer": 25.0, "unit": "percent"}', 'The answer is 25%'))
        self.assertFalse(agree('{"answer": 25, "unit": "percent"}', '{"answer": 26, "unit": "percent"}'))
        self.assertTrue(agree('{"answer": "yes", "unit": "none"}', '{"answer": "Yes", "unit": "none"}'))
        self.assertFalse(agree('{"answer": null, "unit": "none"}', '{"answer": null, "unit": "none"}'))
        self.assertFalse(agree(None, '{"answer": 1, "unit": "number"}'))


if __name__ == '__main__':
    unittest.main()
