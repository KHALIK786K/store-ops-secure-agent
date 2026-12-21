from __future__ import annotations

import asyncio
from typing import Any, Protocol

from store_ops_agent.config import settings
from store_ops_agent.context import current_request_context


class InventoryGateway(Protocol):
    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class MCPInventoryGateway:
    """Official MCP Python SDK client. User identity reaches MCP through an OBO token."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or settings.mcp_base_url).rstrip("/") + "/mcp"

    async def _get_access_token(self) -> str:
        context = current_request_context()
        principal = context.principal
        if settings.demo_mode:
            return principal.access_token
        if not (settings.entra_tenant_id and settings.entra_client_id):
            raise RuntimeError("Entra OBO settings are not configured.")
        from azure.identity.aio import OnBehalfOfCredential

        credential_options: dict[str, Any] = {}
        if settings.entra_client_certificate_path:
            credential_options["client_certificate_path"] = settings.entra_client_certificate_path
        elif settings.entra_client_secret:
            credential_options["client_secret"] = settings.entra_client_secret
        else:
            raise RuntimeError("Configure a certificate or secret for the local OBO proof.")
        async with OnBehalfOfCredential(
            tenant_id=settings.entra_tenant_id,
            client_id=settings.entra_client_id,
            user_assertion=principal.access_token,
            **credential_options,
        ) as credential:
            result = await credential.get_token(f"{settings.mcp_audience}/.default")
            return result.token

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        token = await self._get_access_token()
        async with streamablehttp_client(
            self.base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=30,
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(tool, arguments=arguments)
                if result.isError:
                    message = result.content[0].text if result.content else "Inventory tool failed."
                    raise RuntimeError(message)
                if result.structuredContent is not None:
                    return dict(result.structuredContent)
                if result.content and getattr(result.content[0], "text", None):
                    import json
                    return json.loads(result.content[0].text)
                raise RuntimeError("Inventory MCP returned an empty result.")


class LocalInventoryGateway:
    """In-process adapter reserved for unit tests. Production code uses MCPInventoryGateway."""

    def __init__(self, erp: Any) -> None:
        self.erp = erp
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(0)
        self.calls.append((tool, arguments.copy()))
        if tool == "get_stock":
            return self.erp.stock(arguments["store_id"], arguments["sku"])
        if tool == "recommend_reorder":
            return self.erp.recommend(arguments["store_id"], arguments["sku"])
        if tool == "get_price":
            return self.erp.price(arguments["store_id"], arguments["sku"])
        if tool == "place_order":
            from store_ops_agent.context import current_request_context
            from store_ops_agent.audit import user_ref
            principal = current_request_context().principal
            return self.erp.order(
                key=arguments["idempotency_key"],
                user_ref=user_ref(principal),
                store_id=arguments["store_id"],
                sku=arguments["sku"],
                quantity=arguments["quantity"],
            )
        raise ValueError(f"Tool is not exposed: {tool}")
