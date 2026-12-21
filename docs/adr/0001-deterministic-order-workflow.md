# ADR 0001 — Use an explicit workflow for order placement

## Context

An order changes business state and is subject to a CAD $10,000 limit. The model must not be able to invent a price, skip a limit check, or repeat an order after a timeout.

## Options

1. Let an agent plan and call order tools freely.
2. Use a fixed workflow with a model only for conversation and intent parsing.
3. Use a human approval step for every order.

## Decision

Use a Microsoft Agent Framework workflow with `validate → price → order limit → place → confirm`. A deterministic router extracts the SKU and quantity. MCP enforces the user's store and order permission. The workflow prices the order and checks the limit in code before it can call `place_order`.

## Consequences

The transaction path is predictable and can be tested without a model. It is less flexible than open-ended planning, which is appropriate for an operation that changes stock and money. A stable request ID is required for safe replay. The workflow uses framework file checkpoints and a SQLite journal, while the ERP insert is unique on the request idempotency key.

## Evidence

`tests/security/test_authorization_and_orders.py` checks the approved order, limit rejection, and resume after a simulated interruption.
