from __future__ import annotations

from types import SimpleNamespace

import pytest

from inventory_mcp import server as inventory_server
from store_ops_agent.context import RequestContext, bind_request_context, request_context
from store_ops_agent.erp import MockERP
from store_ops_agent.mcp_client import LocalInventoryGateway
from store_ops_agent.models import Principal
from store_ops_agent.order_workflow import OrderWorkflow
from store_ops_agent.security import AuthenticationError, principal_from_token
from store_ops_agent.service import StoreOpsService


def manager(store_id=118):
    return Principal("manager-subject", frozenset({"StoreManager"}), frozenset({"storeops.chat", "inventory.read", "inventory.order"}), store_id, access_token="demo-manager-118")


def test_mcp_server_enforces_store_boundary(monkeypatch):
    claims = {"sub": "manager-118", "roles": ["StoreManager"], "scp": "inventory.read inventory.order", "store_id": 118}
    monkeypatch.setattr(inventory_server, "get_access_token", lambda: SimpleNamespace(claims=claims, scopes=["inventory.read", "inventory.order"]))
    with pytest.raises(PermissionError, match="assigned store"):
        inventory_server._principal("inventory.read", 119, "corr-cross-store")


def test_platform_admin_cannot_use_inventory_tools(monkeypatch):
    claims = {"sub": "admin", "roles": ["PlatformAdmin"], "scp": "inventory.read inventory.order", "store_id": 118}
    monkeypatch.setattr(inventory_server, "get_access_token", lambda: SimpleNamespace(claims=claims, scopes=["inventory.read", "inventory.order"]))
    with pytest.raises(PermissionError, match="Only a store manager"):
        inventory_server._principal("inventory.read", 118, "corr-admin")


def test_agent_rejects_cross_store_chat(seeded_erp):
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)
    with pytest.raises(PermissionError, match="assigned store"):
        import asyncio
        asyncio.run(service.chat("How many units of SKU 10442 do we have at store 118?", manager(119), request_id="cross-1"))


def test_stock_request_extracts_sku_after_natural_language_prefix(seeded_erp):
    import asyncio
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)

    result = asyncio.run(service.chat("How many units of SKU 10442 do we have, and should I reorder?", manager()))

    assert result["data"]["stock"]["sku"] == "10442"
    assert result["data"]["stock"]["on_hand"] == 12


def test_policy_chat_uses_and_resets_request_context(seeded_erp, monkeypatch):
    import asyncio
    from dataclasses import replace
    from store_ops_agent import service as service_module

    monkeypatch.setattr(
        service_module,
        "settings",
        replace(service_module.settings, foundry_project_endpoint=""),
    )
    audit_events = []
    monkeypatch.setattr(service_module, "audit", lambda **event: audit_events.append(event))
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)
    principal = manager()
    correlation_id = "policy-context-regression"

    result = asyncio.run(
        service.chat(
            "What is the return policy for opened electronics?",
            principal,
            correlation_id=correlation_id,
            request_id="policy-context-regression",
        )
    )

    retrieval_event = next(event for event in audit_events if event["event"] == "agent.policy.retrieval")
    assert result["data"]["grounded"] is True
    assert "returns-and-refunds.md (RET-01)" in result["answer"]
    assert retrieval_event["principal"] == principal
    assert retrieval_event["correlation_id"] == correlation_id
    assert request_context.get() is None


def test_agent_rejects_admin_order(seeded_erp):
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)
    admin = Principal("admin", frozenset({"PlatformAdmin"}), frozenset({"storeops.chat"}), None, access_token="demo-admin")
    with pytest.raises(PermissionError, match="cannot place orders"):
        import asyncio
        asyncio.run(service.chat("Order 2 units of SKU 10442", admin, request_id="admin-order"))


def test_order_under_limit_is_placed_and_replay_is_idempotent(seeded_erp, temporary_checkpoints):
    import asyncio
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)
    first = asyncio.run(service.chat("Order 200 units of SKU 10442.", manager(), request_id="stable-order-request"))
    second = asyncio.run(service.chat("Order 200 units of SKU 10442.", manager(), request_id="stable-order-request"))
    assert first["data"]["order"]["order_id"] == second["data"]["order"]["order_id"]
    assert first["data"]["order"]["total_cents"] == 500_000
    assert len(seeded_erp.list_orders()) == 1
    assert temporary_checkpoints.exists()


def test_over_limit_order_is_rejected_before_place(seeded_erp, temporary_checkpoints):
    import asyncio
    service = StoreOpsService(gateway=LocalInventoryGateway(seeded_erp), erp=seeded_erp)
    result = asyncio.run(service.chat("Order 5,000 units of SKU 20017.", manager(), request_id="over-limit"))
    assert result["data"]["status"] == "rejected"
    assert "CAD $10,000.00" in result["answer"]
    assert len(seeded_erp.list_orders()) == 0


def test_order_resumes_from_framework_checkpoint_after_tool_failure(seeded_erp, temporary_checkpoints):
    import asyncio

    class FailOnceAtPlace(LocalInventoryGateway):
        def __init__(self, erp):
            super().__init__(erp)
            self.failed = False
        async def call(self, tool, arguments):
            if tool == "place_order" and not self.failed:
                self.failed = True
                self.calls.append((tool, arguments.copy()))
                raise RuntimeError("simulated process interruption before ERP call")
            return await super().call(tool, arguments)

    gateway = FailOnceAtPlace(seeded_erp)
    service = StoreOpsService(gateway=gateway, erp=seeded_erp)
    with pytest.raises(RuntimeError, match="simulated process interruption"):
        asyncio.run(service.chat("Order 200 units of SKU 10442.", manager(), request_id="resume-order"))
    resumed = asyncio.run(service.chat("Order 200 units of SKU 10442.", manager(), request_id="resume-order"))
    assert resumed["data"]["order"]["quantity"] == 200
    assert len([tool for tool, _ in gateway.calls if tool == "get_price"]) == 1
    assert len(seeded_erp.list_orders()) == 1


def test_inventory_mcp_returns_rfc9728_metadata_and_401():
    from fastapi.testclient import TestClient
    client = TestClient(inventory_server.app)
    metadata = client.get("/.well-known/oauth-protected-resource/mcp")
    assert metadata.status_code == 200
    assert metadata.json()["authorization_servers"]
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert response.status_code == 401
    assert "resource_metadata" in response.headers.get("www-authenticate", "")


def test_unknown_or_invalid_demo_token_is_rejected():
    with pytest.raises(AuthenticationError):
        principal_from_token("not-a-valid-demo-token")
