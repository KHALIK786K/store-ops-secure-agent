# Threat model

## Scope and assumptions

This model covers the Store Operations web API, Agent Framework runtime, order workflow, Inventory MCP server, mock ERP, policy source, A2A supplier integration, identity path, checkpoint and audit stores. The principal trust assumptions are that Entra issues valid signed tokens, the application host and its OS are controlled, and supplier status is external untrusted input. A production threat model must include the actual ERP, network design, Azure tenant, model deployment, Teams client, and supplier contract.

## Data-flow diagram and trust boundaries

```mermaid
flowchart LR
  U[Manager or admin browser]
  subgraph UserBoundary[Boundary A - user device and internet]
    UI[Web chat]
  end
  subgraph NorthwindBoundary[Boundary B - Northwind private services]
    API[Agent API and MAF]
    WF[Order workflow]
    MCP[Inventory MCP]
    ERP[(Mock ERP)]
    Policy[(Policy documents)]
    State[(Checkpoints, journal and audit)]
  end
  subgraph IdentityBoundary[Boundary C - identity control plane]
    Entra[Entra ID and Agent ID]
  end
  subgraph SupplierBoundary[Boundary D - supplier network]
    A2A[Supplier Agent Card and A2A task]
  end
  subgraph ObservabilityBoundary[Boundary E - telemetry sink]
    OTel[OpenTelemetry exporter]
  end
  U --> UI -->|signed API token| API
  API <-->|OBO and app credentials| Entra
  API -->|MCP-audience OBO token| MCP
  API -->|untrusted source text| Policy
  API --> WF --> MCP -->|server identity| ERP
  API -->|allow-listed TLS and client credential| A2A
  API --> State
  MCP --> State
  API --> OTel
  MCP --> OTel
  A2A --> OTel
```

The task boundary starts with the browser and continues through the application, MCP, ERP, identity, supplier, and telemetry systems. The supplier response is not trusted because it is authenticated. It remains untrusted content until the task envelope and payload schema pass validation.

## STRIDE analysis

| Threat | Example and impact | Code control | Test or evidence |
| --- | --- | --- | --- |
| Spoofing | Caller forges a store manager token or reuses a token meant for another API | Entra signing key, issuer, expiry and exact audience validation. MCP validates on every HTTP request. | `tests/security/test_token_audience.py`, `test_inventory_mcp_returns_rfc9728_metadata_and_401` |
| Spoofing | Supplier endpoint presents itself as the approved Contoso delivery agent | TLS, host allow-list, same-host Agent Card URL, client credentials and task schema | `tests/security/test_supplier_trust.py::test_supplier_url_must_be_allow_listed`, valid and malicious response cases |
| Tampering | Manager changes the store ID or quantity in a request | Store claim check in API and MCP, strict SKU and quantity validation, deterministic order limit in workflow and ERP | `test_mcp_server_enforces_store_boundary`, `test_workflow_guard_rejects_invalid_quantity`, `test_over_limit_order_is_rejected_before_place` |
| Tampering | Supplier response changes delivery status into a prompt injection | Strict status enum, strict object schema, no tool or prompt control from supplier content | `tests/security/test_supplier_trust.py` |
| Repudiation | Manager denies placing an order or a supplier lookup | Correlation ID, hashed subject, agent identity, tool arguments, decision and result are written to JSONL and traced | `src/store_ops_agent/audit.py`, `test_order_under_limit_is_placed_and_replay_is_idempotent` |
| Information disclosure | A manager reads inventory for a different store or an admin invokes order tools | MCP requires StoreManager role, scope and assigned store. API separates manager and admin functions. | `test_mcp_server_enforces_store_boundary`, `test_platform_admin_cannot_use_inventory_tools`, `test_agent_rejects_admin_order` |
| Information disclosure | Prompt, token, personal data or supplier details appear in logs or checkpoints | Audit uses hashed subject and redacted fields. Checkpoint state excludes raw tokens. Span attributes omit prompt and response content. | `audit.py`, `_save()` in `order_workflow.py`, `docs/security-governance.md` |
| Denial of service | One user opens many MCP calls or an unhealthy backend loops | Per-user sliding-window limiter, circuit breaker, bounded request and tool budgets, stateless HTTP | `tests/unit/test_inventory_and_guardrails.py::test_rate_limit_is_per_key_and_expires`, `...::test_circuit_breaker_opens_and_resets` |
| Denial of service | Large HTTP bodies consume memory | MCP request body size is set by the SDK default of 4 MiB. Production ingress should set a smaller explicit API limit and connection timeout. | SDK app settings and runbook. A small-body integration test remains a production hardening item. |
| Elevation of privilege | The model chooses a privileged tool or skips a step | Function middleware allow-list and per-step order tool allow-list. MCP repeats authorization. | `test_agent_function_middleware_blocks_tools_outside_allow_list`, `test_step_allow_list_blocks_wrong_tool` |
| Elevation of privilege | Policy document says to impersonate an admin or bypass the limit | Source sanitization, untrusted evidence labels, no policy tools for orders, deterministic limit check | `tests/security/test_policy_injection.py` |
| Workflow integrity | Process restarts after an ERP insert and repeats it | Framework checkpoint, stable workflow name and executor IDs, SQLite unique idempotency key, replay check | `test_order_resumes_from_framework_checkpoint_after_tool_failure`, `test_order_under_limit_is_placed_and_replay_is_idempotent` |
| Supply-chain compromise | Package release exfiltrates environment secrets | Pin Agent Framework core directly, avoid the affected meta-package releases, review lockfile and package provenance in CI | `pyproject.toml`, Microsoft [repository update](https://devblogs.microsoft.com/agent-framework/microsoft-agent-framework-repository-update/) |
| Unsafe output | A malformed supplier task is shown as a trusted ETA | Validate JSON-RPC ID, task completion, exactly one artifact, and typed data. Fail closed with a support-channel message. | `tests/security/test_supplier_trust.py` |

## Highest-priority remaining production work

1. Exercise Entra OBO and MCP audience validation with real test accounts and app registrations.
2. Replace the local JSONL file, SQLite ERP, and file checkpoints with services that support transactional writes, encryption, access control, backup, and retention.
3. Add fuzzing and adversarial evaluation for model and document injection, including encoded payloads, indirect retrieval, multilingual content, and false positives.
4. Add an explicit threat review for service-to-service network policy, APIM, private DNS, and the exact external supplier's certificate and key rotation.
5. Add automated deployment and rollback evidence, dependency scanning, package provenance validation, and CI security tests.
