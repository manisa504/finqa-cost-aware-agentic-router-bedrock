"""02-E prompt v1 uses only question and report context."""
import unittest

from _support import preview_records
from src.agentroute.prompt import PROMPT_VERSION, build_prompt, prompt_sha256
from src.agentroute.schema import project_request

SENTINEL = 'SENTINEL-PROMPT-91c2'


class PromptTests(unittest.TestCase):

    def setUp(self):
        self.records = preview_records()
        self.request = project_request(self.records[0])

    def test_only_prompt_fields(self):
        prompt = build_prompt(self.request)
        self.assertIn(self.request['question'], prompt)
        self.assertIn('american express | 637 | 647 | 5.0 | 86', prompt)
        self.assertNotIn(self.request['id'], prompt)
        self.assertNotIn('V/2008', prompt)
        qa = self.records[0]['qa']
        for gold in (qa['answer'], qa['program']):
            self.assertNotIn(gold, prompt)
        poisoned = dict(self.request, id=SENTINEL, answer=SENTINEL, extra=SENTINEL)
        self.assertNotIn(SENTINEL, build_prompt(poisoned))
        self.assertEqual(build_prompt(poisoned), prompt)

    def test_contract_and_hash(self):
        prompt = build_prompt(self.request)
        self.assertEqual(PROMPT_VERSION, 'v1')
        for unit in ('percent', 'ratio', 'number', 'none'):
            self.assertIn(f'"{unit}"', prompt)
        self.assertEqual(prompt_sha256(prompt), prompt_sha256(build_prompt(dict(self.request))))
        self.assertEqual(len(prompt_sha256(prompt)), 64)
        other = project_request(self.records[1])
        self.assertNotEqual(prompt_sha256(build_prompt(other)), prompt_sha256(prompt))


if __name__ == '__main__':
    unittest.main()
