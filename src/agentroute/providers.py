"""Model provider interface and an offline, scripted fake provider (no network)."""
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

RETRYABLE_ERRORS = ('throttled', 'transient')
_FIELDS = ('text', 'input_tokens', 'output_tokens', 'latency_ms', 'wall_latency_ms', 'stop_reason', 'error_type')


@dataclass(frozen=True)
class Response:
    text: str = None
    input_tokens: int = None       # None means the provider reported no usage
    output_tokens: int = None
    latency_ms: int = None         # provider-reported latency
    wall_latency_ms: int = None    # measured by the caller
    stop_reason: str = None
    error_type: str = None         # None on success


class FakeProvider:
    """Returns scripted responses keyed by (task_id, model_id, attempt), else a default.

    Script: {"default": {...}, "responses": [{"task_id", "model_id", "attempt", ...fields}]}.
    An unscripted call with no default returns error_type 'unscripted' (not retried).
    """

    name = 'fake'

    def __init__(self, script):
        self.fingerprint = hashlib.sha256(json.dumps(script, sort_keys=True).encode('utf-8')).hexdigest()
        self._default = script.get('default')
        self._scripted = {(r['task_id'], r['model_id'], r['attempt']): r
                          for r in script.get('responses', [])}
        self.calls = 0

    def invoke(self, model_id, prompt, *, task_id, attempt):
        self.calls += 1
        entry = self._scripted.get((task_id, model_id, attempt), self._default)
        if entry is None:
            return Response(error_type='unscripted')
        return Response(**{k: entry.get(k) for k in _FIELDS})


def load_script(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))
