# Security and governance design

This document explains the implemented controls and the work needed to operate the agent in a real Northwind tenant. The POC uses fake records and local demo authentication. Demo mode must remain limited to a developer workstation.

## Security requirements

| ID | POC implementation | Evidence | Gap or production action |
| --- | --- | --- | --- |
| SEC-1 | MCP runs the official OAuth bearer middleware over Streamable HTTP. The verifier checks Entra signing key, issuer, RSA signature, expiry, issued-at, and exact `MCP_AUDIENCE`. Missing or invalid tokens receive a 401 and the SDK's RFC 9728 metadata route. | `InventoryTokenVerifier`, `test_inventory_mcp_returns_rfc9728_metadata_and_401`, `test_mcp_jwt_validation_requires_configured_issuer_audience_and_signature` | The local adapter recognizes random demo credentials stored in ignored `.env`, not OAuth. Register and exercise the real Entra resource and scopes before release. |
| SEC-2 | The agent host obtains a distinct MCP token using `OnBehalfOfCredential`. The SQLite mock is called inside MCP as the server process. No manager token is forwarded to the mock ERP. | `MCPInventoryGateway._get_access_token`, `MockERP` interface | Configure certificate or managed identity, grant OBO consent, and bind the ERP adapter to a least-privilege managed identity. |
| SEC-3 | Every MCP tool requires StoreManager, the correct delegated scope, and an exact matching store claim. API routing also checks the assigned store. | `test_mcp_server_enforces_store_boundary`, `test_agent_rejects_cross_store_chat` | Test role and extension-claim provisioning with Entra's actual emitted token format. |
| SEC-4 | Agent Framework function middleware permits only policy search and caps calls per run. Workflow guardrails define tool allow-lists per stage and validate SKU, quantity and store ID before a tool call. | `test_agent_function_middleware_blocks_tools_outside_allow_list`, `test_agent_function_middleware_enforces_call_budget`, `test_step_allow_list_blocks_wrong_tool`, input-validation tests | Add policy review for any future tool and test its metadata and arguments before registration. |
| SEC-5 | Poisoned policy lines are removed before evidence is given to the model. Retrieved text is labelled untrusted. Supplier statuses use a strict enum and unknown fields are rejected. | `test_poisoned_document_is_neutralized_and_safe_policy_remains`, `test_a2a_client_rejects_malicious_supplier_result` | Add model-based injection evaluation and an independent output review before production. |
| SEC-6 | The client requires an allow-listed supplier hostname, HTTPS outside demo mode, same-host Agent Card URL, no redirects, A2A bearer auth, task envelope validation, and response schema validation. | `tests/security/test_supplier_trust.py` | Exchange tenant ID, resource audience, certificate/key lifecycle and service-level expectations with Contoso. |
| SEC-7 | Runtime settings are read from `.env` in local mode. `.env` is ignored and `.env.example` contains dummy or blank values. | `.gitignore`, `.env.example` | Production must use Key Vault and managed identity or a certificate, not environment secrets in deployment manifests. |
| SEC-8 | Audit records carry timestamp, event, correlation ID, user hash, agent ID, masked arguments, result, decision and active trace ID. Policy, MCP, order, A2A and admin paths record decisions. | `src/store_ops_agent/audit.py`; `test_policy_chat_uses_and_resets_request_context`; `/admin/audit` | The JSONL file is local and unrotated. Use a governed Canadian log store with access controls, retention and write-failure alerting. |
| SEC-9 | OpenTelemetry spans cover agent, policy retrieval, LLM, order workflow, MCP and A2A calls. Spans carry identifiers and operation metadata only. | `src/store_ops_agent/telemetry.py`, span calls in app modules | Configure a private exporter, dashboards, sampling, retention and alert rules. Foundry content logging should be disabled or redacted in the deployment. |
| SEC-10 | Run has a step cap, input token estimate, and a completion token ceiling that reserves budget for model output. The policy function middleware caps calls per run. MCP has a per-user sliding window and repeated-failure circuit breaker. | `test_completion_token_budget_reserves_model_output`, `test_agent_function_middleware_enforces_call_budget`, `test_rate_limit_is_per_key_and_expires`, `test_circuit_breaker_opens_and_resets` | Token estimation is character-based and conservative rather than tokenizer-exact. The limiter and breaker are process-local. Use a model tokenizer where available, a shared rate-limit service or APIM, and distributed breaker state across replicas. |

### Token flow

The user signs in to the Store Operations API and receives a token for `api://northwind-store-ops-agent` with `storeops.chat`. The API checks the issuer, signature, expiry, audience and role. It uses OBO to request a second token for `api://northwind-inventory-mcp` with the manager's delegated inventory scope. MCP validates that token itself and enforces its store claim. The ERP connection is separate and uses the server's least-privilege service identity. A supplier status request uses a third client-credentials token for the supplier's `DeliveryStatus.Read` app role.

## Governance requirements

| ID | Design and implemented evidence | Production action |
| --- | --- | --- |
| GOV-1 | Create a `Northwind Store Operations` Entra Agent ID blueprint, then create a separate identity for the running agent. Keep baseline permissions minimal. The app host uses OBO for the user's MCP access. | Create the blueprint through the Entra Agent ID workflow, set named owner and sponsor, define its identifier URI and app roles, consent only required scopes, and test sign-in and audit attribution. |
| GOV-2 | The local registry seeds `northwind-store-ops-agent` and `contoso-delivery-agent` with sample owner and sponsor entries. | Register both assets in Agent 365. Replace sample assignees with named employees before production. Record purpose, endpoint, tools, model, data classes, risk rating, identity, owner, sponsor and lifecycle date. |
| GOV-3 | Admin APIs support register, review, enable and disable. The active agent checks registry state before handling a request. PlatformAdmin cannot read stock or place orders. | Review access every 90 days. Disable idle agents after 90 days unless a sponsor renews them. Kill switch sequence is disable ingress, revoke app grants, disable the Entra Agent ID, invalidate sessions, and verify traffic stops within five minutes. Decommission identity, supplier trust, resources, and data according to retention. |
| GOV-4 | No conversation body is persisted by default. Sample policies and dummy records stay local. Audit arguments are masked. | Keep production model, search, hosting, storage, and telemetry in Canada Central or Canada East when available and approved. Label policies with Microsoft Purview sensitivity labels. Apply DLP rules that prevent payment-card data, secrets, and customer personal data from entering prompts, retrieval, exports, or supplier calls. Proposed retention is 30 days for operational traces and 180 days for audit, subject to Northwind policy. |
| GOV-5 | STRIDE threat model maps risks to controls and tests in `docs/threat-model.md`. | Review after any new tool, model, supplier, data source, or identity permission. Complete a security sign-off after the real Azure topology is known. |

### Identity blueprint permissions

Use one blueprint for this application identity boundary. Do not include the supplier identity in the same credential boundary. The blueprint may hold the baseline app configuration, approved certificate, and app-role declarations for the Store Operations agent. Grant only the following access.

- Store Operations API delegated scope `storeops.chat` for signed-in managers and platform admins.
- MCP delegated scopes `inventory.read` and `inventory.order` for manager OBO requests. The MCP server still checks `StoreManager` and store assignment.
- Supplier application role `DeliveryStatus.Read` for the delivery integration. It cannot write supplier records or query other services.
- Separate admin role `AgentRegistry.Admin` for a small named platform-admin group. Do not grant this role to the agent identity.
- No Graph, mail, HR, payment, broad ERP, directory-reading, or tenant administration permissions.

Entra Agent ID blueprints declare shared properties and permissions. An administrator still has to consent to the permissions. Assign Azure RBAC roles to the concrete identities because blueprint declarations do not grant those roles. Microsoft documents the blueprint and agent identity model in [Agent 365 identity](https://learn.microsoft.com/en-us/microsoft-agent-365/developer/identity).

### Ownership and lifecycle

The starter registry uses two clearly labelled sample assignees so the local demo has complete metadata. The proposed accountable positions are the Retail Operations Product Owner and the Retail Identity and Security Sponsor. Replace these with actual named people in Agent 365. The supplier integration gets a Northwind integration owner and a supplier relationship sponsor who can revoke the endpoint and credential.

At each access review, confirm that the agent's business owner, sponsor, supplier integration, roles, app permissions, endpoint allow-list, model, prompt version, data classes and telemetry destination remain necessary. Remove permissions before reassigning ownership. Disable an agent while an owner or sponsor is missing. Expire unused identities and delete the blueprint only after all child identities and resource grants have been retired.

### Data protection and records

Policy documents are internal or confidential according to their content. Use Purview labels at ingestion and preserve labels on retrieval. DLP should inspect uploads, prompts, model outputs, logs and exports. Never ingest payment-card records, customer personal data, or secrets. Supplier payloads are restricted to store, supplier, delivery status, ETA and reference.

The POC's local JSONL audit file has no automatic cleanup. That is a known prototype gap. Production retention must follow the records schedule and Canadian residency requirement. The proposed 30-day operational telemetry and 180-day audit values are planning choices only. Data owners and legal/privacy must approve them. Apply encryption at rest, TLS in transit, least-privilege RBAC, access review, backup and deletion verification.

## Evidence gaps

- No live Entra or OBO round trip was run because the repository has no tenant credentials.
- No Azure resources or Agent 365 licence were used. Service region and model residency remain to be confirmed.
- No production retention service, Purview policy, DLP rule, private endpoint, APIM policy, or shared limiter is deployed.
- The POC audit file is unrotated and should be treated as test data only.
- The required 4:17 demo video is included as `demo-video.mp4`. It was captured from the local dummy-data application with Windows Game Bar. It does not demonstrate live Entra, Foundry, or production Azure integration.
