from __future__ import annotations

import re
from typing import Any

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.fastmcp import FastMCP

from store_ops_agent.audit import audit
from store_ops_agent.config import settings
from store_ops_agent.erp import MockERP
from store_ops_agent.security import AuthenticationError, CircuitBreaker, SlidingWindowRateLimiter, decode_entra_token
from store_ops_agent.telemetry import get_tracer

erp = MockERP()
rate_limiter = SlidingWindowRateLimiter(settings.mcp_rate_limit_per_minute)
circuit_breaker = CircuitBreaker(settings.mcp_circuit_failures, settings.mcp_circuit_reset_seconds)
SKU = re.compile(r"^[0-9A-Z][0-9A-Z-]{2,19}$")
tracer = get_tracer("inventory_mcp.server")


class InventoryTokenVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            if settings.demo_mode:
                from store_ops_agent.security import _demo_principal
                principal = _demo_principal(token)
                claims = {
                    "sub": principal.subject,
                    "roles": list(principal.roles),
                    "scp": " ".join(principal.scopes),
                    "store_id": principal.store_id,
                    "aud": settings.mcp_audience,
                    "iss": "demo-local-issuer",
                    "exp": 4_102_444_800,
                }
            else:
                claims = decode_entra_token(token, audience=settings.mcp_audience)
                if not claims.get("exp"):
                    return None
            scopes = set(str(claims.get("scp", "")).split())
            if isinstance(claims.get("roles"), list):
                scopes.update(str(role) for role in claims["roles"])
            expires_at = int(claims.get("exp", 0))
            return AccessToken(
                token=token,
                client_id=str(claims.get("azp") or claims.get("appid") or "store-ops-agent"),
                scopes=list(scopes),
                expires_at=expires_at,
                subject=str(claims.get("oid") or claims.get("sub") or "unknown"),
                resource=str(claims.get("aud") or settings.mcp_audience),
                claims=claims,
            )
        except Exception as exc:
            if isinstance(exc, AuthenticationError):
                return None
            return None


def _new_mcp_server() -> FastMCP:
    issuer = settings.entra_issuer or "https://login.microsoftonline.com/demo-tenant/v2.0"
    resource_url = settings.mcp_resource_url if not settings.demo_mode else settings.mcp_base_url.rstrip("/") + "/mcp"
    auth = AuthSettings(
        issuer_url=issuer,
        resource_server_url=resource_url,
        required_scopes=[],
        scopes_supported=list(settings.mcp_required_scopes),
        validate_token_resource=False,  # InventoryTokenVerifier validates exact MCP_AUDIENCE itself.
    )
    return FastMCP(
        "Inventory MCP",
        auth=auth,
        token_verifier=InventoryTokenVerifier(),
        stateless_http=True,
        host="127.0.0.1",
    )


mcp = _new_mcp_server()


def _principal(permission: str, store_id: int, correlation_id: str) -> tuple[dict[str, Any], str]:
    token = get_access_token()
    if token is None:
        raise PermissionError("Authentication is required.")
    claims = token.claims or {}
    roles = set(claims.get("roles", []))
    scopes = set(str(claims.get("scp", "")).split())
    scopes.update(token.scopes or [])
    if "StoreManager" not in roles and "store_manager" not in roles:
        raise PermissionError("Only a store manager can use inventory tools.")
    if permission not in scopes:
        raise PermissionError(f"The token is missing the {permission} permission.")
    try:
        own_store = int(claims.get("store_id", claims.get("extension_StoreId")))
    except (ValueError, TypeError):
        raise PermissionError("The caller has no assigned store.")
    if own_store != store_id:
        raise PermissionError("You can only access inventory for your assigned store.")
    subject = str(claims.get("oid") or claims.get("sub") or "unknown")
    return claims, subject


def _tool_call(
    name: str,
    permission: str,
    store_id: int,
    sku: str,
    arguments: dict[str, Any],
    operation: Any,
) -> dict[str, Any]:
    correlation_id = str(arguments.get("correlation_id") or "mcp-unlinked")
    try:
        principal_claims, subject = _principal(permission, store_id, correlation_id)
        if not SKU.fullmatch(sku):
            raise ValueError("SKU format is invalid.")
        rate_limiter.check(subject)
        with tracer.start_as_current_span(f"mcp.tool.{name}") as span:
            span.set_attribute("correlation.id", correlation_id)
            span.set_attribute("mcp.tool.name", name)
            circuit_breaker.before_call()
            try:
                result = operation()
                circuit_breaker.succeeded()
            except Exception:
                circuit_breaker.failed()
                raise
        audit(event=f"mcp.tool.{name}", principal=_principal_object(principal_claims, subject), correlation_id=correlation_id, arguments={key: value for key, value in arguments.items() if key != "correlation_id"}, result="ok", decision="allowed")
        return result
    except Exception as exc:
        token = get_access_token()
        claims = token.claims if token is not None else {}
        subject = str(claims.get("oid") or claims.get("sub") or "unauthenticated")
        audit(event=f"mcp.tool.{name}", principal=_principal_object(claims, subject), correlation_id=correlation_id, arguments={key: value for key, value in arguments.items() if key != "correlation_id"}, result="denied", decision=type(exc).__name__)
        raise


def _principal_object(claims: dict[str, Any], subject: str):
    from store_ops_agent.models import Principal
    return Principal(
        subject=subject,
        roles=frozenset(claims.get("roles", [])),
        scopes=frozenset(set(str(claims.get("scp", "")).split()) | set(claims.get("roles", []))),
        store_id=claims.get("store_id", claims.get("extension_StoreId")),
        agent_id="northwind-store-ops-agent",
        claims={},
    )


@mcp.tool()
def get_stock(store_id: int, sku: str, correlation_id: str = "") -> dict[str, Any]:
    """Read current stock for a SKU at the caller's own store."""
    return _tool_call("get_stock", "inventory.read", store_id, sku, locals(), lambda: erp.stock(store_id, sku))


@mcp.tool()
def recommend_reorder(store_id: int, sku: str, correlation_id: str = "") -> dict[str, Any]:
    """Compare current stock to its reorder point and suggest a quantity."""
    return _tool_call("recommend_reorder", "inventory.read", store_id, sku, locals(), lambda: erp.recommend(store_id, sku))


@mcp.tool()
def get_price(store_id: int, sku: str, correlation_id: str = "") -> dict[str, Any]:
    """Read the current mock ERP unit price in CAD for order calculations."""
    return _tool_call("get_price", "inventory.read", store_id, sku, locals(), lambda: erp.price(store_id, sku))


@mcp.tool()
def place_order(store_id: int, sku: str, quantity: int, idempotency_key: str, correlation_id: str = "") -> dict[str, Any]:
    """Place one idempotent order for the caller's own store, subject to CAD 10,000."""
    arguments = {"store_id": store_id, "sku": sku, "quantity": quantity, "idempotency_key": "sha256"}
    principal_claims: dict[str, Any] = {}
    subject = "unauthenticated"
    try:
        principal_claims, subject = _principal("inventory.order", store_id, correlation_id)
        if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1 or quantity > 10_000:
            raise ValueError("Quantity must be a whole number between 1 and 10,000.")
        if not re.fullmatch(r"[a-f0-9]{64}", idempotency_key):
            raise ValueError("The order idempotency key is invalid.")
        if not SKU.fullmatch(sku):
            raise ValueError("SKU format is invalid.")
        rate_limiter.check(subject)
    except Exception as exc:
        token = get_access_token()
        claims = token.claims if token is not None else {}
        subject = str(claims.get("oid") or claims.get("sub") or subject)
        audit(event="mcp.tool.place_order", principal=_principal_object(claims, subject), correlation_id=correlation_id or "mcp-unlinked", arguments=arguments, result="denied", decision=type(exc).__name__)
        raise
    try:
        with tracer.start_as_current_span("mcp.tool.place_order") as span:
            span.set_attribute("correlation.id", correlation_id)
            circuit_breaker.before_call()
            result = erp.order(key=idempotency_key, user_ref=subject[:16], store_id=store_id, sku=sku, quantity=quantity)
            circuit_breaker.succeeded()
        audit(event="mcp.tool.place_order", principal=_principal_object(principal_claims, subject), correlation_id=correlation_id or "mcp-unlinked", arguments=arguments, result="replayed" if result.get("replayed") else "placed", decision="allowed")
        return result
    except Exception as exc:
        audit(event="mcp.tool.place_order", principal=_principal_object(principal_claims, subject), correlation_id=correlation_id or "mcp-unlinked", arguments=arguments, result="failed", decision=type(exc).__name__)
        circuit_breaker.failed()
        raise


def create_app():
    return mcp.streamable_http_app()


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)
