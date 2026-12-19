"""03-A Bedrock provider: request shape, response mapping, error classes. Stub client, no network."""
import unittest

from _support import ROOT  # noqa: F401
from botocore.exceptions import (
    ClientError, ConnectTimeoutError, EndpointConnectionError, ReadTimeoutError,
)
from src.agentroute.providers import RETRYABLE_ERRORS
from src.agentroute.providers_bedrock import BedrockProvider, client_config


class StubClient:
    def __init__(self, outcome):
        self.outcome = outcome
        self.requests = []

    def converse(self, **kwargs):
        self.requests.append(kwargs)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def ok(text='{"answer": 7, "unit": "number"}'):
    return {'output': {'message': {'role': 'assistant', 'content': [{'text': text}]}},
            'stopReason': 'end_turn', 'usage': {'inputTokens': 1200, 'outputTokens': 15, 'totalTokens': 1215},
            'metrics': {'latencyMs': 640}}


def client_error(code):
    return ClientError({'Error': {'Code': code, 'Message': 'x'}}, 'Converse')


class RequestTests(unittest.TestCase):

    def test_request_and_mapping(self):
        clock = iter([10.0, 10.75])
        stub = StubClient(ok())
        provider = BedrockProvider(stub, region='us-east-2', clock=lambda: next(clock))
        r = provider.invoke('us.amazon.nova-micro-v1:0', 'PROMPT', task_id='t', attempt=1)
        req = stub.requests[0]
        self.assertEqual(req['modelId'], 'us.amazon.nova-micro-v1:0')
        self.assertEqual(req['messages'], [{'role': 'user', 'content': [{'text': 'PROMPT'}]}])
        self.assertEqual(req['inferenceConfig'], {'maxTokens': 512, 'temperature': 0})
        self.assertNotIn('system', req)
        self.assertEqual((r.text, r.input_tokens, r.output_tokens, r.latency_ms, r.wall_latency_ms,
                          r.stop_reason, r.error_type),
                         ('{"answer": 7, "unit": "number"}', 1200, 15, 640, 750, 'end_turn', None))

    def test_sdk_retries_disabled(self):
        config = client_config()
        self.assertEqual(config.retries['total_max_attempts'], 1)
        self.assertEqual(config.read_timeout, 60)

    def test_multi_part_text_and_missing_usage(self):
        response = ok()
        response['output']['message']['content'] = [{'text': 'part one '}, {'text': 'part two'}]
        del response['usage']
        r = BedrockProvider(StubClient(response), region='us-east-2').invoke('m', 'p', task_id='t', attempt=1)
        self.assertEqual(r.text, 'part one part two')
        self.assertIsNone(r.input_tokens)

    def test_fingerprint_tracks_settings(self):
        a = BedrockProvider(StubClient(ok()), region='us-east-2').fingerprint
        b = BedrockProvider(StubClient(ok()), region='us-east-1').fingerprint
        c = BedrockProvider(StubClient(ok()), region='us-east-2', max_tokens=256).fingerprint
        self.assertEqual(len({a, b, c}), 3)


class ErrorMappingTests(unittest.TestCase):

    def test_error_mapping(self):
        cases = {
            client_error('ThrottlingException'): ('throttled', 0),
            client_error('ModelTimeoutException'): ('transient', None),
            client_error('ServiceUnavailableException'): ('transient', None),
            client_error('InternalServerException'): ('transient', None),
            client_error('ValidationException'): ('validation', 0),
            client_error('AccessDeniedException'): ('access_denied', 0),
            client_error('ResourceNotFoundException'): ('not_found', 0),
            client_error('SomethingNew'): ('client_error', None),
            EndpointConnectionError(endpoint_url='https://x'): ('transient', 0),
            ConnectTimeoutError(endpoint_url='https://x'): ('transient', 0),
            ReadTimeoutError(endpoint_url='https://x'): ('uncertain', None),
            ConnectionResetError('reset'): ('uncertain', None),
        }
        for exc, (error_type, tokens) in cases.items():
            code = ((getattr(exc, 'response', None) or {}).get('Error') or {}).get('Code', '')
            with self.subTest(exc=type(exc).__name__ + code):
                r = BedrockProvider(StubClient(exc), region='us-east-2').invoke('m', 'p', task_id='t', attempt=1)
                self.assertEqual(r.error_type, error_type)
                self.assertEqual(r.input_tokens, tokens)
                self.assertEqual(r.output_tokens, tokens)
                self.assertIsNone(r.text)
        self.assertIn('throttled', RETRYABLE_ERRORS)
        self.assertIn('transient', RETRYABLE_ERRORS)
        self.assertNotIn('uncertain', RETRYABLE_ERRORS)


if __name__ == '__main__':
    unittest.main()
