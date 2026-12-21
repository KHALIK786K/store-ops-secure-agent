# ADR 0002 — Protect Inventory MCP with an OAuth resource server

## Context

Inventory tools expose store-specific stock and order operations over Streamable HTTP. The MCP server must verify that the access token is meant for this resource and must make the user's store boundary enforceable below the agent.

## Options

1. Trust a user or model prompt to name the right store.
2. Accept a shared application key.
3. Validate a signed Entra access token as an OAuth resource server and authorize every tool request.

## Decision

Use the official MCP Python SDK authorization middleware. In production, validate the Entra issuer, RSA signature, expiry, audience, and permissions on each request. Publish RFC 9728 protected-resource metadata and return `401` for missing or invalid tokens. Require a manager role, an inventory scope, and a matching store claim inside each tool.

The agent host obtains a separate MCP-audience token through Entra OBO. Inventory MCP uses its own server identity when it calls the mock ERP. The incoming web token is never sent to the ERP.

## Consequences

Local demo mode uses explicit sample principals and skips cryptographic OAuth. It cannot be used outside the local POC. Production setup must register the API, grant the delegated scopes, configure OBO, and validate tokens from the actual tenant. This gives the MCP server an independent authorization boundary.

## Evidence

`tests/security/test_authorization_and_orders.py` checks RFC 9728 metadata, `401`, cross-store denial, and admin denial. `tests/security/test_token_audience.py` checks issuer, audience, algorithm, and required claims passed to JWT verification.
