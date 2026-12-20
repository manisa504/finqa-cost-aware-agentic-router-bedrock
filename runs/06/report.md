# 06 held-out study: frozen policy vs premium

Policy **learned(0.75)** (sha f8ee9cbf5676). Held-out tasks: 477. Verdict: **FAILED** (failed: G1, G3)

G1 and G2 use the paired replay of the frozen policy on the held-out matrix (identical responses). G3 uses measured latencies. Replayed and measured latencies are never mixed.

| Gate | Rule | Result | Value | 95% CI |
|---|---|---|---|---|
| G1 | cost per success at least 30% lower than premium (point estimate) | FAIL | reduction 0.02106 (policy $0.001425385062 vs premium $0.001456049844 per success) | [0.009437, 0.034648] |
| G2 | lower 95% bound of accuracy difference (policy - premium) above -2 pp | PASS | Δ -0.0020964361 (0.67086 vs 0.672956) | [-0.0065079459, 0.0] |
| G3 | live policy p95 latency (measured) <= 1.2 x premium p95 wall latency (measured) | FAIL | policy p95 3044.0 ms (measured) vs premium p95 840 ms (measured) | n/a |

## Secondary (descriptive)

- Live policy (measured): accuracy 0.66457, cost $0.456192740000, cost per success $0.001439093817, p50/p95 591.8/3044.0 ms, statuses {'abstained': 11, 'answered': 466}.
- Replayed policy: accuracy 0.67086, cost $0.456123220000, escalation 0.0, low-confidence 0.052411, p95 722 ms (replayed).
- Single us.amazon.nova-lite-v1:0 (replayed): accuracy 0.538784, strict 0.410901, cost $0.035127600000, cost per success $0.000136683268.
- Single us.amazon.nova-micro-v1:0 (replayed): accuracy 0.285115, strict 0.243187, cost $0.020451480000, cost per success $0.000150378529.
- Single us.amazon.nova-pro-v1:0 (replayed): accuracy 0.672956, strict 0.616352, cost $0.467392000000, cost per success $0.001456049844.
- Live attempts: not recorded (this live run predates per-attempt logging), so retries cannot be separated from slow single calls.

Phases: {'matrix': 'complete', 'live': 'complete'}. Accuracy counts every task; failures, abstentions, stops and uncertain calls are incorrect. Estimated costs only; billing is reconciled separately.
