"""02-A grading rules and 02-B abstain/invalid handling."""
import json
import unittest
from decimal import Decimal

from _support import ROOT  # noqa: F401  (puts the repo root on sys.path)
from src.agentroute.grader import AmbiguousLabel, grade, make_gold, parse_number


def js(answer, unit=None):
    body = {'answer': answer}
    if unit is not None:
        body['unit'] = unit
    return json.dumps(body)


class GoldTests(unittest.TestCase):

    def test_percent_scale_detection(self):
        self.assertEqual(make_gold('93.5%', 0.935).value, Decimal('93.5'))
        self.assertEqual(make_gold('24.69%', 24.69136).value, Decimal('24.69136'))
        self.assertEqual(make_gold('93.5%', 0.935).kind, 'percent')
        self.assertEqual(make_gold('yes', 'yes').kind, 'yesno')
        self.assertEqual(make_gold('$ 1.01', 1.01).kind, 'number')
        # 36197 / 1189 = 30.44 as a ratio is 3044%: consistent, not ambiguous
        self.assertEqual(make_gold('3044%', 30.44323).value, Decimal('3044.323'))

    def test_ambiguous_labels(self):
        cases = {
            ('50%', 0.3): 'percent_scale_inconsistent',
            ('[22] : we did', 4.0): 'answer_not_numeric',
            ('18.6', 19.2): 'answer_exe_inconsistent',
            ('5', 'maybe'): 'exe_ans_not_numeric',
        }
        for (answer, exe), reason in cases.items():
            with self.subTest(answer=answer):
                with self.assertRaises(AmbiguousLabel) as ctx:
                    make_gold(answer, exe)
                self.assertEqual(ctx.exception.reason, reason)


class GradeTests(unittest.TestCase):

    def test_percent_scale(self):
        gold = make_gold('93.5%', 0.935)
        expect = [
            (js(93.5, 'percent'), True, True, 'json'),
            (js(0.935, 'ratio'), True, False, 'json'),
            ('The answer is 0.935', True, False, 'fallback'),
            ('about 93.5%', True, True, 'fallback'),
            (js(0.935, 'percent'), False, False, 'json'),
            (js(9.35, 'percent'), False, False, 'json'),
            (js('93.5', 'number'), True, True, 'json'),
        ]
        for text, correct, strict, fmt in expect:
            with self.subTest(text=text):
                g = grade(gold, text)
                self.assertEqual((g.correct, g.strict_correct, g.format), (correct, strict, fmt))

    def test_tolerance(self):
        gold = make_gold('127.40', 127.4)
        self.assertTrue(grade(gold, js(127.4, 'number')).correct)
        self.assertTrue(grade(gold, js(127.404, 'number')).correct)
        self.assertFalse(grade(gold, js(127.406, 'number')).correct)
        self.assertFalse(grade(gold, js(127.6, 'number')).correct)
        whole = make_gold('688', 688)
        self.assertTrue(grade(whole, js(688.4, 'number')).correct)
        self.assertFalse(grade(whole, js(688.6, 'number')).correct)
        # the rounded answer string is accepted as well as the executed value
        rounded = make_gold('60.3%', 0.60306)
        self.assertTrue(grade(rounded, js(60.3, 'percent')).correct)
        self.assertTrue(grade(rounded, js(60.306, 'percent')).correct)
        self.assertFalse(grade(rounded, js(60.4, 'percent')).correct)

    def test_negatives(self):
        gold = make_gold('-5.2', -5.2)
        for text, correct in (('-5.2', True), ('(5.2)', True), ('−5.2', True), ('5.2', False),
                              (js('(5.2)', 'number'), True), (js(5.2, 'number'), False)):
            with self.subTest(text=text):
                self.assertEqual(grade(gold, text).correct, correct)

    def test_yes_no_units(self):
        gold = make_gold('yes', 'yes')
        self.assertTrue(grade(gold, js('Yes', 'none')).correct)
        self.assertTrue(grade(gold, js(True)).correct)
        self.assertTrue(grade(gold, 'YES.').correct)
        self.assertFalse(grade(gold, js('no', 'none')).correct)
        self.assertEqual(grade(gold, js(1, 'number')).outcome, 'invalid')
        plain = make_gold('5.2', 5.2)
        g = grade(plain, js(5.2, 'percent'))
        self.assertTrue(g.correct)
        self.assertTrue(g.unit_mismatch)
        self.assertFalse(g.strict_correct)
        self.assertFalse(grade(plain, js(5.2, 'number')).unit_mismatch)

    def test_abstain_invalid(self):
        gold = make_gold('12', 12)
        for text, outcome in (('', 'abstain'), (None, 'abstain'), ('ABSTAIN', 'abstain'),
                              (js(None, 'none'), 'abstain'), (js('abstain'), 'abstain'),
                              ('no number here', 'invalid'), ('{"answer": 12, ', 'fallback-correct'),
                              (js('twelve', 'number'), 'invalid')):
            with self.subTest(text=text):
                g = grade(gold, text)
                if outcome == 'fallback-correct':  # broken JSON falls back to the last number
                    self.assertEqual((g.outcome, g.format), ('correct', 'fallback'))
                else:
                    self.assertEqual(g.outcome, outcome)
                    self.assertFalse(g.correct)

    def test_fallback_answer_phrase(self):
        """REVIEW 02 G1: in plain text, the number after the last 'answer is/:' wins."""
        gold = make_gold('93.5%', 0.935)
        for text in ('The answer is 93.5% (rounded to 1 decimal place).',
                     'Step 1: 187 / 200. Answer: 93.5% between 2007 and 2008',
                     'First answer is 12, corrected answer = 93.5%. See note 4.'):
            with self.subTest(text=text):
                g = grade(gold, text)
                self.assertEqual((g.outcome, g.format), ('correct', 'fallback'))
        # no answer phrase: the last number is used (documented limitation, still non-compliant)
        self.assertEqual(grade(gold, 'Growth was 93.5% between 2007 and 2008').parsed_answer, '2008')

    def test_json_followed_by_text(self):
        """REVIEW 02 G2: the first valid JSON object with an answer is used."""
        gold = make_gold('93.5%', 0.935)
        g = grade(gold, '{"answer": 93.5, "unit": "percent"} Note: {computed from table}')
        self.assertEqual((g.outcome, g.format), ('correct', 'json'))
        g = grade(gold, 'Working {not json} then {"answer": 0.935, "unit": "ratio"}')
        self.assertEqual((g.outcome, g.format), ('correct', 'json'))
        g = grade(gold, '{"answer": 10, "unit": "percent"} {"answer": 93.5, "unit": "percent"}')
        self.assertEqual((g.outcome, g.format), ('wrong', 'json'))  # first committed answer counts

    def test_parse_number(self):
        self.assertEqual(parse_number('$ 1,234.5'), Decimal('1234.5'))
        self.assertEqual(parse_number('2458.3 million'), Decimal('2458.3'))
        self.assertEqual(parse_number('.4'), Decimal('0.4'))
        self.assertEqual(parse_number('(5.2)'), Decimal('-5.2'))
        self.assertIsNone(parse_number('1.91% and 3.2%'))
        self.assertIsNone(parse_number('abc'))
        self.assertIsNone(parse_number('1e400'))


if __name__ == '__main__':
    unittest.main()
