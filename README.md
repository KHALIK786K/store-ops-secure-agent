# Northwind Store Operations Assistant

This is a local proof of concept for a store manager who needs a quick answer about policy, stock, a replenishment order, or a supplier delivery. It uses Microsoft Agent Framework for policy-answer generation when a Foundry endpoint is configured, an Agent Framework workflow for orders, an authenticated Streamable HTTP Inventory MCP server, and a small A2A supplier mock. Orders and access decisions stay in deterministic code, where they can be tested and audited.

The sample contains invented store, SKU, inventory, policy, and delivery data only. It is not connected to a real ERP, supplier, Entra tenant, or Agent 365 registry. Local demo authentication is intentionally a small adapter. Production authentication is Entra JWT validation and OBO, described in [security and governance](docs/security-governance.md).

## What works

- Five sample policy documents, citations, an explicit no-answer response, and an intentionally poisoned test document that is sanitized before use
- `get_stock`, `recommend_reorder`, `get_price`, and `place_order` tools exposed by Inventory MCP over Streamable HTTP
- Entra JWT signature, issuer, audience, time, and scope validation in non-demo mode, with RFC 9728 protected-resource metadata
- Per-store authorization in the MCP server and separate store checks in the agent API
- A five-step Agent Framework order workflow with file checkpoints, a durable SQLite journal, a deterministic CAD $10,000 limit, and an idempotent ERP insert
- A supplier mock with an A2A Agent Card and JSON-RPC task endpoint, allow-listed discovery, asynchronous response handling, strict response validation, and a malicious-response fixture
- Role-gated platform-admin registration, review, and kill-switch endpoints
- JSONL audit events, OpenTelemetry spans, per-user MCP rate limits, a tool circuit breaker, and per-run step and token budgets
- A small local web chat in place of the optional Teams front end

## Prerequisites

- Python 3.11 through 3.14
- PowerShell on Windows, or a shell with equivalent commands
- Optional Azure CLI sign-in and a Microsoft Foundry project if you want model-generated policy wording

The application is deliberately pinned to `agent-framework-core==1.29.0`. It does not install the `agent-framework` meta-package. Microsoft documented that the meta-package releases 1.26.1 and 1.26.2 were compromised on November 17, 2026. The official notice states that other Agent Framework Python packages were not affected and that the malicious releases were removed. See the [Microsoft repository update](https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-repository-update/).

## Local setup

1. Create and activate a virtual environment.

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. Install the app, tests, and optional Foundry client.

   ```powershell
   python -m pip install -e ".[test,foundry]"
   ```

3. Copy the sample configuration and keep the local copy private.

   ```powershell
   Copy-Item .env.example .env
   python scripts/init_local_demo.py
   ```

4. Load the dummy stock data.

   ```powershell
   python scripts/load_seed.py
   ```

5. Start all three local services with the helper script.

   ```powershell
   .\scripts\start_local_demo.ps1
   ```

6. Open the browser URL, choose Store 118, and try the five prompts in the sidebar. The services bind to loopback only.

   ```powershell
   Start-Process http://127.0.0.1:8000
   ```

7. Run the full test suite and golden-set evaluator.

   ```powershell
   python -m pytest
   python scripts/run_evaluation.py
   .\scripts\check_live_demo.ps1
   ```

   The live check requires the services started in step 5 and creates dummy order records.

8. Stop the local services when finished.

   ```powershell
   .\scripts\stop_local_demo.ps1
   ```

9. To run policy wording through Microsoft Agent Framework, set `FOUNDRY_PROJECT_ENDPOINT` and `FOUNDRY_MODEL` in `.env`, then run `az login` before restarting the chat app. The local deterministic policy path is used when those settings are blank.

## Demo accounts

| Account | Role | Store | Example token |
| --- | --- | ---: | --- |
| Store manager | StoreManager | 118 | Generated in the ignored local `.env` |
| Store manager | StoreManager | 119 | Generated in the ignored local `.env` |
| Platform admin | PlatformAdmin | none | Generated in the ignored local `.env` |

The initializer creates random local-only values for these identities and the supplier mock in the ignored `.env` file. They are recognized only when `DEMO_MODE=true`. They are not OAuth tokens and must never be used outside a local demo. The UI obtains the sample identities only from the loopback-only `/demo-identities` endpoint.

## Example prompts

- “What is the return policy for opened electronics?”
- “How many units of SKU 10442 do we have, and should I reorder?”
- “Order 200 units of SKU 10442.”
- “Order 5,000 units of SKU 20017.”
- “When will the Contoso Foods delivery arrive for store 118?”

Use the Store 119 account and ask about Store 118 to see the cross-store denial. Use the platform-admin account to review the registry and verify that stock and order actions remain unavailable.

## Documentation

- [Solution architecture](docs/solution-architecture.md)
- [Threat model](docs/threat-model.md)
- [Security and governance](docs/security-governance.md)
- [API and tool contracts](docs/contracts.md)
- [Operations runbook](docs/runbook.md)
- [Evaluation report](docs/evaluation.md)
- [AI usage note](docs/ai-usage.md)
- [Recording-ready demo walkthrough](docs/demo-script.md)
- [Architecture decision records](docs/adr/)

## Known limitations

- No Microsoft 365 Teams client is included. The web chat is the requested POC fallback.
- The local demo uses random credentials stored in ignored `.env`. Entra JWT and OBO code is present, but a real tenant registration and live token flow have not been exercised here.
- The sample supplier uses a local HTTP endpoint and a demo bearer token. Production mode requires HTTPS, an exact host allow-list, and an Entra client-credentials token.
- The mock ERP and workflow journal use SQLite. Production needs a real ERP adapter and a shared database with transactional idempotency.
- The online Foundry model path needs a configured endpoint and credentials. Automated results in this repository come from the deterministic offline path.
- The local OTel exporter is optional. An Application Insights or OTLP destination must be configured to view remote traces.
- The required 4:17 local screen recording is included as [`demo-video.mp4`](demo-video.mp4). It uses Windows Game Bar with the real local application and dummy data. Live Entra, Foundry, and production integrations are not shown.
