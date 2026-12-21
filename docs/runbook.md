# Operations runbook

## Local proof-of-concept launch

1. From the repository root, create and activate a Python virtual environment.
2. Install `python -m pip install -e ".[test,foundry]"`.
3. Copy `.env.example` to `.env`. Leave `DEMO_MODE=true` for the local demo.
4. Run `python scripts/load_seed.py` to load only dummy stock data.
5. Start Inventory MCP on `127.0.0.1:8001` in terminal one.
6. Start the supplier mock on `127.0.0.1:8002` in terminal two.
7. Start the agent API on `127.0.0.1:8000` in terminal three.
8. Open the web chat. Verify manager 118 can read store 118, and manager 119 cannot read store 118.
9. Run `python -m pytest` and `python scripts/run_evaluation.py`.
10. Review the order correlation ID in the admin audit endpoint and confirm the log contains the workflow, MCP and ERP events.

Exact copy-paste commands and the video walkthrough are in `docs/demo-script.md`.

## Production deployment outline

1. Provision separate Azure Container Apps for agent, MCP and supplier integration services in a Canadian region approved for each dependency.
2. Put the agent and MCP behind private ingress. Expose only an authenticated front door. Use private DNS and restrict egress to Entra, the model endpoint, approved supplier URL, telemetry, and ERP gateway.
3. Create Entra app registrations for the Store Operations API and Inventory MCP. Define `storeops.chat`, `inventory.read`, `inventory.order`, and `AgentRegistry.Admin` with least privilege.
4. Configure OBO from the agent app to the MCP resource. Use managed identity or a certificate stored in Key Vault. Confirm the issued audience and claims in a test tenant.
5. Register the agent identity blueprint, concrete Agent ID, supplier integration identity, owners and sponsors. Record the agent in Agent 365.
6. Deploy a real ERP adapter with a unique idempotency constraint and durable order workflow checkpoint storage. Keep the total limit check in both workflow and ERP boundary.
7. Set an approved model deployment, search index and telemetry destination. Disable content logging or confirm redaction.
8. Run the security, evaluation, load, availability and rollback tests before switching production ingress.

## Secret rotation

1. Identify each credential, owner, dependent service, current expiry and downstream audience.
2. Create a new Key Vault version or certificate. Do not replace the only working credential until the new one is confirmed.
3. Grant the new version to the minimum managed identity and test token issuance against the correct audience.
4. Roll out the new version to the agent and supplier integration. Confirm successful OBO or client-credential calls and audit records.
5. Revoke the old secret or certificate and remove cached tokens where supported.
6. Review Entra sign-ins, Key Vault access, telemetry, and supplier traffic for unexpected use.
7. Update the rotation record and expire the old certificate. For an exposed credential, use the compromised-identity procedure below instead of routine rotation.

## Kill switch and disable

Only a platform admin with `AgentRegistry.Admin` may disable the agent. The local endpoint is `POST /admin/northwind-store-ops-agent/disable`. The agent checks the registry status before every request and should reject new work immediately. In production, add a control-plane kill switch that also blocks ingress, disables the Entra Agent ID, revokes grants, and prevents background workflow resumption. The operating target is to stop new requests within five minutes. Keep audit access available for investigation.

To re-enable, the admin must record a review, restore only required permissions, validate the identity and supplier boundaries, run smoke tests, and then call the enable action. Re-enable actions are audited.

## Compromised agent identity response

1. Disable the agent via the registry and ingress kill switch. If the identity itself is suspected, disable the Entra Agent ID and revoke relevant service-principal credentials and grants.
2. Stop or quarantine running instances. Preserve logs, trace IDs, image digest, deployment revision and sign-in records for investigation.
3. Revoke access tokens and credentials, rotate Key Vault secrets and certificates, remove cached credentials, and invalidate workflow sessions as appropriate.
4. Review Entra sign-ins, OBO grants, Azure activity, Key Vault access, ERP order activity, supplier A2A tasks, and audit records for the incident window.
5. Identify whether any access was used to read another store, place an order, call the supplier, or access unrelated data. Notify security and privacy owners under incident procedure.
6. Rebuild from a known-good image and dependency set. Scan the host and build environment. Do not assume a package downgrade removes malware or reverses secret theft.
7. Reissue a fresh identity only after the owner, sponsor and security approver accept the remediation. Run the security and evaluation suites before enabling production traffic.
8. Record root cause, timeline, impact, control failures and corrective actions.

## Supplier incident

If the Agent Card host changes, TLS validation fails, an artifact schema fails, a task times out, or malicious content is detected, do not retry against a different URL automatically. Disable the supplier integration in the registry, retain correlation and task IDs, contact the supplier through an approved channel, and verify their identity and signing material. Keep manager fallback messaging available.

## Rollback

1. Set the agent and supplier integration to disabled.
2. Route users to the previous store policy and ERP processes.
3. Roll back the agent image and configuration to the last signed and evaluated release. Keep the database schema compatible.
4. Reconcile all orders by idempotency key before re-enabling to avoid duplicate placement.
5. Confirm prior supplier trust, app permissions and model configuration. Run smoke tests for policy citation, stock access, order limit rejection, and admin boundary.
6. Restore traffic gradually and watch authorization denials, workflow failures, token usage and audit continuity.

## Common operational checks

| Symptom | First checks |
| --- | --- |
| 401 from MCP | Check issuer, JWKS reachability, token expiry, audience, OBO scope and RFC 9728 metadata |
| 403 for a manager | Check role, `store_id` claim, delegated scope, and that the requested store matches the claim |
| Order workflow stops | Check checkpoint store, workflow version, request ID, ERP idempotency entry and journal stage |
| Over-limit request appeared placed | Confirm ERP total and unique key. Stop writes, preserve audit trail, and investigate before retry |
| A2A fails | Check exact host allow-list, TLS chain, Agent Card skill, client credential audience, task ID and response schema |
| Logs contain more than expected | Disable content instrumentation, restrict log access, preserve evidence, and follow data incident procedure |

## Retention note

The POC audit JSONL is unrotated. It is only for local dummy data and should be deleted at the end of a demo. Production retention and deletion must be controlled by approved policy, not by this file behavior.
