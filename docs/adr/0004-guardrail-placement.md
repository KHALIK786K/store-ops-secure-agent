# ADR 0004 — Keep enforcement at the tool boundary

## Context

Prompt wording is not a reliable enforcement mechanism. The same policy must hold if a model, UI, or caller is changed.

## Options

1. Put all restrictions in the system prompt.
2. Check the request only in the web UI.
3. Enforce identity, scopes, store ownership, argument shape, workflow-step tool allow-lists, rate limits, and order limits at the service boundaries.

## Decision

Use layered code controls. The API authenticates the caller and assigns a role. The Agent Framework function middleware exposes only the policy search tool. The workflow guard blocks tools that are invalid for a step and validates SKU, quantity, and store ID. Inventory MCP validates its OAuth principal, permission, and assigned store. The ERP adapter repeats the order limit and idempotency constraints.

## Consequences

The controls are more repetitive, but each downstream boundary fails closed. Tests can exercise the MCP boundary directly without relying on the agent's prompt or router.

## Evidence

`tests/unit/test_inventory_and_guardrails.py` checks the tool allow-list and input guards. `tests/security/test_authorization_and_orders.py` checks MCP store and role enforcement.
