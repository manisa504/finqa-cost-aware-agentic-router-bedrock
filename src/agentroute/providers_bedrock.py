"""Amazon Bedrock provider (Converse API). The SDK's own retries are off: the harness retries and logs."""
import hashlib
import json
import time

from botocore.config import Config
from botocore.exceptions import (
    ClientError, ConnectTimeoutError, EndpointConnectionError, ReadTimeoutError,
)

from .providers import Response

MAX_TOKENS = 512
TEMPERATURE = 0

# ClientError code -> (error_type, tokens). Tokens 0: rejected before inference, not billed.
# Tokens None: usage unknown, the harness charges the full reservation (conservative).
_CLIENT_ERRORS = {
    'ThrottlingException': ('throttled', 0),
    'ModelTimeoutException': ('transient', None),
    'ServiceUnavailableException': ('transient', None),
    'InternalServerException': ('transient', None),
    'ValidationException': ('validation', 0),
    'AccessDeniedException': ('access_denied', 0),
    'ResourceNotFoundException': ('not_found', 0),
    'ServiceQuotaExceededException': ('quota_exceeded', 0),
}


def client_config():
    return Config(retries={'total_max_attempts': 1, 'mode': 'standard'},
                  read_timeout=60, connect_timeout=10)


class BedrockProvider:
    name = 'bedrock'

    def __init__(self, client, *, region, max_tokens=MAX_TOKENS, temperature=TEMPERATURE, clock=time.monotonic):
        self._client = client
        self._clock = clock
        self.region = region
        self.max_tokens = max_tokens
        self.temperature = temperature
        settings = {'api': 'converse', 'region': region, 'max_tokens': max_tokens, 'temperature': temperature}
        self.fingerprint = hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()

    @classmethod
    def from_profile(cls, profile, region):
        import boto3  # imported here so offline paths never need credentials
        session = boto3.Session(profile_name=profile, region_name=region)
        return cls(session.client('bedrock-runtime', config=client_config()), region=region)

    def invoke(self, model_id, prompt, *, task_id, attempt):
        started = self._clock()
        try:
            response = self._client.converse(
                modelId=model_id,
                messages=[{'role': 'user', 'content': [{'text': prompt}]}],
                inferenceConfig={'maxTokens': self.max_tokens, 'temperature': self.temperature},
            )
        except ClientError as exc:
            code = exc.response.get('Error', {}).get('Code', '')
            error_type, tokens = _CLIENT_ERRORS.get(code, ('client_error', None))
            return self._error(error_type, tokens, started)
        except (EndpointConnectionError, ConnectTimeoutError):
            return self._error('transient', 0, started)        # never reached the service
        except (ReadTimeoutError, ConnectionError, OSError):
            return self._error('uncertain', None, started)     # sent, outcome unknown: may be billed
        wall = round((self._clock() - started) * 1000)
        parts = response.get('output', {}).get('message', {}).get('content', [])
        text = ''.join(p['text'] for p in parts if isinstance(p, dict) and isinstance(p.get('text'), str))
        usage = response.get('usage') or {}
        return Response(text=text,
                        input_tokens=usage.get('inputTokens'), output_tokens=usage.get('outputTokens'),
                        latency_ms=(response.get('metrics') or {}).get('latencyMs'),
                        wall_latency_ms=wall, stop_reason=response.get('stopReason'))

    def _error(self, error_type, tokens, started):
        return Response(input_tokens=tokens, output_tokens=tokens, error_type=error_type,
                        wall_latency_ms=round((self._clock() - started) * 1000))
