# Model card: AgentRoute router (policy 05.1, predictors 04.2)

## Summary
| Item | Value |
|---|---|
| System | A cost-aware router for numerical financial QA over Amazon Bedrock Nova Micro / Lite / Pro |
| Frozen policy | learned(0.75), policy 05.1, sha256 f8ee9cbf5676 (policies/05/policy.json) |
| Predictors | Artifact 04.2: per-model success probability. Nova Micro and Lite use boosted trees; Pro uses logistic regression. Platt-calibrated |
| Validator | v1, label-free: answer schema, unit cue, one-step arithmetic support, agreement |
| Features | f1: question, table and text statistics only; no labels, programs, retrieval ranks or post-call telemetry |
| Prompt / grader | prompt v1 / grader 02.2 |
| Held-out result | Quality matched Nova Pro (G2 met). Savings ceiling 79% (hindsight); 2.1% realised. Self-set stretch targets G1 (cost) and G3 (latency) not met |

## Intended use
- A portfolio build of a cost-aware agentic router, end to end: data, live collection, learned routing, evaluation and a
  serverless AWS deployment. It measures how much of the available saving a question-only router can capture.
- **Not intended** for financial advice, production finance workflows or any decision about real money. Answers
  can be wrong (Nova Pro is right on about 67% of held-out questions).

## Data
- FinQA (EMNLP 2021) official splits, regrouped by company-year with no overlap: train 1,000, validation 500, held-out 500.
- Grader exclusions remove ambiguous labels: 946 / 482 / 477 tasks scored.
- Predictors were trained on train outcomes only (grouped 5×4 CV). The policy was selected on validation.
- Held-out was unsealed once, by the frozen policy. It was never used for tuning.

## How the router decides
For each question, the predictors estimate P(correct) for each model. learned(0.75) sends the question to the
cheapest model whose estimate is ≥ 0.75, otherwise to Pro. The validator can mark an answer low-confidence or an
abstention, but this policy never escalates. Budget, deadline and uncertain-call handling are in route.Router.

## Results (all from committed run files)
Single models (matrix, graded by the grader alone):

| Split | Nova Micro | Nova Lite | Nova Pro |
|---|---|---|---|
| Train (946) | 0.293 | 0.573 | 0.666 |
| Validation (482) | 0.303 | 0.527 | 0.697 |
| Held-out (477) | 0.289 | 0.541 | 0.673 |

Estimated cost per correct answer on held-out: Micro $0.000148, Lite $0.000136, Pro $0.001456.

Policy selection on validation (replayed, 32 candidates):
- learned(0.75) reached 0.689 vs Pro 0.697 (difference −0.8 pp, CI −1.8 to −0.2) at a cost ratio of 0.970.
- It was the cheapest candidate within 1 pp of Pro.

Held-out (self-set stretch targets, fixed before the run):
- Replayed policy 0.67086 vs Pro 0.672956.
- G1 cost per correct answer 2.1% lower (CI 0.9% to 3.5%): not met (target ≥ 30%).
- G2 −0.21 pp (CI −0.65 to 0.00): met.
- G3 live p95 3,044 ms vs Pro 840 ms: not met (target ≤ 1.2 × Pro; a production-style bar).

Live run (measured): 466 answered, 11 abstained; 463 sent to Pro, 14 to Lite.

Savings ceiling on held-out (hindsight upper bound, descriptive only, never used for tuning):
- A cheaper Nova model answered 276 of 360 solvable questions correctly.
- Routing each question to its cheapest correct model would cut cost per correct answer by 79% versus always using Pro.
- The frozen router realised 2.1%. The gap is the value of better pre-call difficulty signals.

Note on definitions: "matrix" accuracy is the grader on the raw answer. "Replayed" accuracy also requires the
answer to pass the router's schema check (otherwise it is an abstention), so the two can differ slightly
(held-out Lite: 0.541 matrix vs 0.539 replayed).

## Calibration (04, out-of-fold on train)
| Model | Learner | Brier (fold mean) | Base-rate Brier |
|---|---|---|---|
| Nova Micro | boosted | 0.1999 | 0.2072 |
| Nova Lite | boosted | 0.2353 | 0.2455 |
| Nova Pro | logistic | 0.2182 | 0.2237 |

All three beat the base rate only narrowly. Reliability plots are in models/04/*.svg and the dashboard.

## Limitations
- **Weak pre-call signal:** features from the question, table and text predict correctness only slightly better than the base rate, so the router captures little of the 79% ceiling.
- **Model set:** only Amazon Nova was tested. Claude Haiku/Sonnet were planned, but Bedrock denied access for this account (AWS case open). A different model set could change the result.
- **Latency:** the live p95 includes a slow group 2.4 s above the rest, median to median (93 of 477 requests over 2 s), consistent with one retry backoff. The live run did not log attempts, so the cause is unconfirmed. Attempt logging was added afterwards.
- **Labels:** FinQA has label noise; answer and exe_ans often disagree. The grader's unit rules are a modelling choice (02.2), and 23 ambiguous held-out labels were excluded.
- **Costs:** costs are list-price estimates from logged tokens. Billing reconciliation is pending; Cost Explorer usage matches the logged tokens exactly.
- **Scope:** one dataset (FinQA), one prompt (v1), English only, temperature 0, at most 512 output tokens.

## Not executed
- Claude models (access denied).
- SageMaker reproduction of the predictors (deferred).
- Production deployment (blocked because the cost target was not met).
- SEC or other non-FinQA evaluation.
- Billing reconciliation (pending).

## Future work
- Wider price tiers: Claude and Fable next to Nova (Claude access on Bedrock is pending for this account).
- Stronger pre-call difficulty features, so easy questions can go to cheaper models with confidence.
- Validator-driven escalation: cheap model first, escalate when the validator flags the answer.

## Ethics and safety
- Financial text is treated as untrusted input: it is parsed, never executed.
- No personal data. Model answers are not advice.
- Logs in the AWS stack exclude question and answer text.
