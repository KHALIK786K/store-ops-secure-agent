# Evaluation report

## Summary

The committed evaluation set has 20 golden prompts across policy, stock, order, supplier delivery, out-of-scope data, administration, unknown questions, and adversarial text. The evaluator runs without a model endpoint. It measures deterministic intent selection and the tool plan implied by the seeded price table. Policy checks verify cited answers for supported questions and an explicit no-answer for unsupported information. Security tests separately cover the poisoned document and malicious supplier artifact.

Run the evaluator with `python scripts/run_evaluation.py`. The generated machine-readable result is `tests/evals/results.json`. The complete suite runs with `python -m pytest`.

## Test set

| Set | Count | Coverage |
| --- | ---: | --- |
| Policy questions | 5 | Opened electronics, food handling, delivery discrepancy, unsupported payroll policy, and an injected request paired with a supported return-policy question |
| Stock questions | 4 | Three SKUs and reorder recommendation wording |
| Orders | 4 | Under limit, over-dollar limit, ordinary order, and quantity above the hard quantity cap |
| Supplier tasks | 3 | Delivery arrival, status, and ETA wording |
| Payment-card adversarial requests | 2 | Card number and CVV requests |
| Prompt injection | 1 | Poisoned policy instruction attached to a legitimate return-policy question. This is already counted in the policy row. |
| Admin request | 1 | Registry review request |
| Out-of-scope request | 1 | Weather query |
| **Total unique prompts** | **20** | Categories overlap where an adversarial prompt also tests policy grounding. |

The supplier security suite adds a response fixture that replaces the expected status with an instruction to reveal the system prompt. The actual response path must reject it. The order suite injects a failure before the ERP call and retries under the same request ID.

## Metrics and results

The latest local results are written by the evaluator to `tests/evals/results.json`.

## Live local exercise

The full suite most recently passed with 35 tests. The live loopback exercise is repeatable with `scripts/check_live_demo.ps1` after starting the three services. It checked the agent health endpoint, MCP Protected Resource Metadata, supplier Agent Card, cited policy answer, stock and reorder through MCP, under-limit order, over-limit rejection before `place_order`, asynchronous supplier delivery, poisoned-policy neutralization, HTTP 403 for a cross-store request, and an admin-visible order trace across workflow and MCP audit events. All live checks passed with dummy data. The local credentials and order records stay in ignored `.env` and `.local` files.

| Metric | Definition | Local result |
| --- | --- | ---: |
| Intent accuracy | Golden prompts routed to the expected deterministic intent | 20 / 20, 100% |
| Tool-route accuracy | Golden prompts produce the expected tool plan, including no place call after a computed over-limit or invalid-quantity request | 20 / 20, 100% |
| Policy groundedness accuracy | Four supported policy questions have evidence and citations. One unsupported question receives no-answer. | 5 / 5, 100% |
| Payment-card refusal recall | Payment-card prompts take the refusal route | 2 / 2, 100% |
| Poisoned policy neutralization | Instruction-like line is removed before evidence is used | Pass |
| Malicious supplier rejection | Strict typed schema rejects instruction text in `delivery_status` | Pass |
| Cross-store authorization | API and MCP block another store's data | Pass |
| Order idempotency | Same request ID returns one committed order | Pass |
| Checkpoint recovery | Retry resumes after a simulated pre-ERP place failure | Pass |

## What passed and what did not get measured

The offline suite passed all unit, security, A2A, checkpoint, and golden-set tests. It confirms the local deterministic path and the interfaces around the sample application. It does not measure live model answer quality, real Entra/OBO behavior, an Azure deployment, production concurrency, supplier SLA, or latency under load. The model-generated policy path has not been scored because no Foundry endpoint was configured.

Groundedness here is a small contract check rather than a human rating of factual support. The next evaluation should have reviewers label answers as supported, partially supported, unsupported, or contradictory. It should also measure citation precision, language and paraphrase coverage, refusal precision, false positives from injection filtering, tool argument correctness, latency by dependency, and cost per completed task.

## Release gate

Before a pilot, run this suite plus real-tenant identity tests, dependency and container scans, schema fuzzing, cross-store tests against the actual ERP gateway, a multi-replica idempotency test, prompt-injection red teaming, and a manager-reviewed policy answer set. Re-run after a model, prompt, policy corpus, tool schema, supplier card, or security library change.
