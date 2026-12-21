# API and tool contracts

## Shared conventions

- HTTP JSON uses UTF-8.
- `correlation_id` is opaque, has a maximum length of 80 characters, and is reused across one request chain.
- Store IDs are integers from 1 through 999 in the demo.
- SKUs match `^[0-9A-Z][0-9A-Z-]{2,19}$`.
- A manager can act only on the store ID in the validated token.
- Amounts are integer cents in the mock ERP and CAD in manager-facing responses.
- Errors do not include bearer tokens or raw policy text.

## Agent API

### `POST /api/chat`

Requires a bearer token for the Store Operations API and the `storeops.chat` scope.

```json
{
  "message": "Order 200 units of SKU 10442.",
  "conversation_id": "optional-session-label",
  "request_id": "stable-client-generated-request-id"
}
```

The client should reuse `request_id` when retrying the same order. The response contains an answer, citation list, structured data, and correlation ID. The backend generates opaque identifiers if the client omits them.

```json
{
  "answer": "Order ORD-... is confirmed for 200 units of SKU 10442 at store 118. Total: CAD $5,000.00.",
  "citations": [],
  "data": {"order": {"status": "placed", "quantity": 200, "total_cents": 500000}},
  "correlation_id": "opaque-id"
}
```

| HTTP status | Meaning |
| ---: | --- |
| 200 | Completed answer or a safe business refusal |
| 400 | Invalid business input such as SKU format or order quantity |
| 401 | Missing or invalid bearer token |
| 403 | Role, scope, or store check failed |
| 429 | Run budget or rate limit reached |
| 502 | Downstream or workflow failure with a safe message |

### Admin endpoints

Every `/admin/*` route requires `PlatformAdmin` and `AgentRegistry.Admin` in production. Admins cannot call stock or order tools.

| Method and path | Purpose |
| --- | --- |
| `GET /admin/registry` | Review agent IDs, owner, sponsor, status and registration date |
| `POST /admin/register` | Register an ID with display name, owner, sponsor and optional enabled state |
| `POST /admin/{agent_id}/disable` | Kill switch for new requests |
| `POST /admin/{agent_id}/enable` | Re-enable after a recorded review |
| `GET /admin/audit?correlation_id=...` | Review masked records for one request |

## Inventory MCP

Transport is Streamable HTTP at `/mcp`. Protected-resource metadata is returned at `/.well-known/oauth-protected-resource/mcp`. The MCP server is an OAuth resource server. It validates a token on every request and uses its process or managed identity for the ERP call.

All tools return a JSON object and may raise a typed MCP error for invalid arguments, missing scope, store mismatch, SKU not found, rate limit, or upstream failure.

### `get_stock`

```json
{"store_id":118,"sku":"10442","correlation_id":"opaque-id"}
```

Success includes `store_id`, `sku`, `on_hand`, `reorder_point`, `unit_price_cents`, and `supplier`. Requires manager role and `inventory.read`.

### `recommend_reorder`

```json
{"store_id":118,"sku":"10442","correlation_id":"opaque-id"}
```

Success includes current stock, reorder point, recommended quantity, boolean `should_reorder`, and a short reason. Requires manager role and `inventory.read`.

### `get_price`

```json
{"store_id":118,"sku":"10442","correlation_id":"opaque-id"}
```

Success returns `unit_price_cents` and `currency`. It is used only by the order workflow. Requires manager role and `inventory.read`.

### `place_order`

```json
{"store_id":118,"sku":"10442","quantity":200,"idempotency_key":"64 lowercase hexadecimal characters","correlation_id":"opaque-id"}
```

Requires manager role and `inventory.order`. Quantity must be an integer between 1 and 10,000. The MCP server and ERP enforce the CAD $10,000 ceiling independently. The response contains `order_id`, quantity, unit price, total, status, created time and `replayed`. A repeated key returns the original order and never inserts another one.

## Order workflow YAML contract

`config/order-workflow.yaml` fixes the order path to five steps.

| Step | Allowed tool | Checks and side effects |
| --- | --- | --- |
| `validate` | none | SKU format, integer quantity and upper quantity bound |
| `price` | `get_price` | Read unit price through MCP and calculate integer-cent total |
| `order_limit` | none | Reject totals above 1,000,000 cents and audit reason |
| `place` | `place_order` | MCP repeats authorization and limit checks. ERP insert is unique by idempotency key. |
| `confirm` | none | Return existing or new order confirmation |

The workflow framework checkpoint captures business state. The bearer token is only in the request context and is not stored in checkpoint data.

## A2A Agent Card and task contract

### Agent Card

The supplier serves `GET /.well-known/agent-card.json` over the approved host. It advertises `delivery-status` and a JSON-RPC endpoint. Production discovery requires HTTPS and client credentials. The POC is local and permits HTTP only when demo mode is enabled.

### Request

The client sends JSON-RPC 2.0 `message/send`. The text part contains a JSON task payload with `store_id` and `supplier`. No customer name, personal information, or bearer token is embedded in the task text.

```json
{
  "jsonrpc": "2.0",
  "id": "request-id",
  "method": "message/send",
  "params": {
    "message": {
      "messageId": "message-id",
      "role": "user",
      "parts": [{"kind": "text", "text": "{\"store_id\":118,\"supplier\":\"Contoso Foods\"}"}]
    }
  }
}
```

### Completed task

The response must echo the JSON-RPC ID, contain a completed task, and include exactly one artifact and one text part. Its text parses to a strict object.

```json
{
  "store_id": 118,
  "supplier": "Contoso Foods",
  "delivery_status": "in_transit",
  "eta": "tomorrow between 09:00 and 11:00 local time",
  "shipment_reference": "CF-118-8842"
}
```

`delivery_status` is one of `in_transit`, `scheduled`, `delayed`, `delivered`, or `unknown`. Extra fields, control characters, instruction-like content, mismatched task IDs, wrong store, or wrong status are rejected.

## Error codes and safe handling

| Code or condition | Meaning | Manager-facing action |
| --- | --- | --- |
| HTTP 401 `invalid_token` | Missing or invalid authentication | Sign in again |
| HTTP 403 or MCP permission error | Missing role, scope or store permission | Explain the denied operation without exposing token claims |
| `invalid_arguments` | SKU, quantity or store format is invalid | Ask for corrected business input |
| `order_limit_exceeded` | Calculated total exceeds CAD $10,000 | Show total, limit and that no order was placed |
| `idempotent_replay` | Same request was already committed | Return original order ID and confirmation |
| `rate_limited` | Per-user request budget reached | Ask caller to retry later |
| `circuit_open` | Repeated backend failures | Direct manager to the approved ERP or supplier channel |
| `supplier_schema_rejected` | Supplier task is malformed or untrusted | Do not use response. Direct manager to approved supplier channel |
