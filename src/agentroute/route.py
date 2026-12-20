"""Policy executor (05): budget ledger, deadline, idempotent requests, bounded retries, fail-closed uncertainty.

Router.answer(request_id, request, deadline_ms) runs a frozen Policy against live (or fake) providers.
- Before each call: skip the model if its p95 latency would pass the deadline, or if its worst-case reservation
  does not fit the ledger. After the call: settle to the actual cost, or keep the reservation if usage is missing.
- An `uncertain` outcome stops the request: no escalation, the reservation stays charged.
- A repeated request_id returns the stored result without calling again (also when it arrives concurrently).
The Ledger's reserve/settle pair is the interface 07 maps onto DynamoDB conditional writes.
"""
import json
import random
import threading
import time
from decimal import Decimal
from pathlib import Path

from .bench import BACKOFF_SECONDS, DEFAULT_MAX_TOKENS, MAX_RETRIES, _attempt_cost, reservation
from .policy import Skip, Uncertain
from .prompt import build_prompt
from .providers import RETRYABLE_ERRORS, Response


class Ledger:
    """Thread-safe funds: reserve(amount) -> token or None; settle(token, charge)."""

    def __init__(self, funds):
        self.funds = Decimal(funds)
        self.reserved = Decimal(0)
        self.spent = Decimal(0)
        self._open = {}
        self._next = 0
        self._lock = threading.Lock()

    def reserve(self, amount):
        with self._lock:
            if self.spent + self.reserved + amount > self.funds:
                return None
            self._next += 1
            self._open[self._next] = amount
            self.reserved += amount
            return self._next

    def settle(self, token, charge):
        with self._lock:
            self.reserved -= self._open.pop(token)
            self.spent += charge

    def remaining(self):
        with self._lock:
            return self.funds - self.spent - self.reserved


class Store:
    """Idempotency store: one result per request_id, optionally appended to a JSONL file."""

    def __init__(self, path=None):
        self._results, self._inflight = {}, {}
        self._lock = threading.Lock()
        self.path = Path(path) if path else None
        if self.path and self.path.exists():
            for line in self.path.read_text(encoding='utf-8').splitlines():
                rec = json.loads(line)
                self._results[rec['request_id']] = rec

    def get(self, request_id):
        with self._lock:
            return self._results.get(request_id)

    def results(self):
        with self._lock:
            return dict(self._results)

    def claim(self, request_id):
        """('done', result) if known (waiting for an in-flight twin), else ('mine', None)."""
        while True:
            with self._lock:
                if request_id in self._results:
                    return 'done', self._results[request_id]
                event = self._inflight.get(request_id)
                if event is None:
                    self._inflight[request_id] = threading.Event()
                    return 'mine', None
            event.wait()  # the twin finished or crashed; look again

    def release(self, request_id):
        """Give up a claim without a result (a crash), so the request can run again."""
        with self._lock:
            event = self._inflight.pop(request_id, None)
        if event:
            event.set()

    def put(self, request_id, result):
        with self._lock:
            self._results[request_id] = result
            if self.path:
                with open(self.path, 'a', encoding='utf-8') as handle:
                    handle.write(json.dumps(result, sort_keys=True) + '\n')
            event = self._inflight.pop(request_id, None)
        if event:
            event.set()


class Router:

    def __init__(self, policy, providers, ledger, store, prices, p95_ms, predictor, clock=time.monotonic,
                 max_retries=MAX_RETRIES, max_tokens=DEFAULT_MAX_TOKENS, sleep=time.sleep, seed=None):
        self.policy, self.ledger, self.store = policy, ledger, store
        self.providers = providers if isinstance(providers, dict) else {m: providers for m in policy.models}
        self.prices, self.p95, self.predictor, self.clock = prices, p95_ms, predictor, clock
        self.max_retries, self.max_tokens = max_retries, max_tokens
        self.sleep, self._jitter = sleep, random.Random(seed)

    def _reserve_amount(self, model, request):
        return reservation(build_prompt(request), self.prices[model], self.max_tokens)

    def answer(self, request_id, request, deadline_ms):
        state, result = self.store.claim(request_id)
        if state == 'done':
            return result
        try:
            result = self._run(request_id, request, deadline_ms)
        except BaseException:  # a crash is not an outcome: release the claim so the request can run again
            self.store.release(request_id)
            raise
        self.store.put(request_id, result)
        return result

    def _run(self, request_id, request, deadline_ms):
        start = self.clock()
        prompt = build_prompt(request)
        spent = [Decimal(0)]

        def call(model):
            for attempt in range(1, self.max_retries + 2):
                if attempt > 1:  # same backoff as the benchmark: 2 s, then 4 s, plus up to 0.5 s jitter
                    wait = BACKOFF_SECONDS * 2 ** (attempt - 2) + self._jitter.uniform(0, 0.5)
                    if ((self.clock() - start) + wait) * 1000 + self.p95[model] > deadline_ms:
                        raise Skip('deadline')
                    self.sleep(wait)
                if (self.clock() - start) * 1000 + self.p95[model] > deadline_ms:
                    raise Skip('deadline')
                amount = reservation(prompt, self.prices[model], self.max_tokens)
                token = self.ledger.reserve(amount)
                if token is None:
                    raise Skip('budget')
                try:
                    response = self.providers[model].invoke(model, prompt, task_id=request_id, attempt=attempt)
                except Exception:  # noqa: BLE001 - counted as an unretried error, reservation charged
                    response = Response(error_type='exception')
                cost = _attempt_cost(response, self.prices[model])
                charge = cost if cost is not None else amount
                self.ledger.settle(token, charge)
                spent[0] += charge
                if response.error_type == 'uncertain':
                    raise Uncertain()
                if response.error_type in RETRYABLE_ERRORS and attempt <= self.max_retries:
                    continue
                return response.text if response.error_type is None else None
            return None

        decision = self.policy.run(request, self.predictor(request), call)
        return {'request_id': request_id, 'status': decision.status, 'answer_text': decision.text,
                'final_model': decision.final_model, 'calls': decision.calls,
                'low_confidence': decision.low_confidence, 'skipped': decision.skipped,
                'cost_usd': format(spent[0], 'f'), 'trace': decision.trace, 'policy': self.policy.name}
