# ADR 0003 — Trust the supplier through discovery controls and schemas

## Context

Supplier status is external data. The integration must discover the supplier capability without allowing arbitrary destinations and must not treat supplier text as instructions.

## Options

1. Read a hard-coded supplier response in the agent.
2. Fetch and call a supplier Agent Card at any URL it advertises.
3. Fetch the card from an approved TLS host, authenticate the task, constrain the task schema, and validate the response before using it.

## Decision

Use A2A JSON-RPC `message/send` with discovery from `/.well-known/agent-card.json`. Check that the base URL is allow-listed and uses HTTPS outside demo mode. Require a client-credentials bearer token. Reject redirects and card endpoints whose host or scheme differs from the approved endpoint. Parse the completed task and validate the delivery artifact against a strict Pydantic schema with controlled status values.

## Consequences

This POC uses a local HTTP host and a fixed demo token so the demo works without tenant setup. The production branch uses OAuth client credentials. The supplier is independently run and its status text is never passed as agent instructions.

## Evidence

`tests/security/test_supplier_trust.py` covers allow-list rejection, a valid result, and a malicious result that fails schema validation.
