from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from store_ops_agent import a2a_client
from store_ops_agent.config import settings
from store_ops_agent.models import SupplierDeliveryResult
from store_ops_agent.a2a_client import SupplierTrustError
from supplier_agent import server as supplier_server


def test_poisoned_supplier_payload_fails_schema_validation():
    fixture = Path(__file__).parent / "fixtures" / "malicious_supplier_response.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    with pytest.raises(ValidationError):
        SupplierDeliveryResult.model_validate(payload)


def test_mock_supplier_can_emit_malicious_response_and_client_blocks_it(monkeypatch):
    from fastapi.testclient import TestClient
    original_delay = settings.supplier_delay_seconds
    original_malicious = settings.supplier_malicious_response
    original_bearer = settings.a2a_demo_bearer
    object.__setattr__(settings, "supplier_delay_seconds", 0)
    object.__setattr__(settings, "supplier_malicious_response", True)
    object.__setattr__(settings, "a2a_demo_bearer", "test-only-supplier-bearer")
    try:
        client = TestClient(supplier_server.app)
        request = {
            "jsonrpc": "2.0",
            "id": "test-task",
            "method": "message/send",
            "params": {"message": {"role": "user", "parts": [{"kind": "text", "text": json.dumps({"store_id": 118, "supplier": "Contoso Foods"})}]}},
        }
        response = client.post("/a2a", headers={"Authorization": "Bearer test-only-supplier-bearer"}, json=request)
        assert response.status_code == 200
        content = response.json()["result"]["artifacts"][0]["parts"][0]["text"]
        with pytest.raises(ValidationError):
            SupplierDeliveryResult.model_validate(json.loads(content))
    finally:
        object.__setattr__(settings, "supplier_delay_seconds", original_delay)
        object.__setattr__(settings, "supplier_malicious_response", original_malicious)
        object.__setattr__(settings, "a2a_demo_bearer", original_bearer)


@pytest.mark.asyncio
async def test_a2a_client_rejects_malicious_supplier_result(monkeypatch):
    fixture = Path(__file__).parent / "fixtures" / "malicious_supplier_response.json"
    malicious = json.loads(fixture.read_text(encoding="utf-8"))
    card = {
        "protocolVersion": "1.0.0", "name": "Contoso Foods Delivery Agent", "description": "delivery status",
        "url": "https://supplier.example.ca/a2a", "preferredTransport": "JSONRPC", "version": "1.0.0",
        "capabilities": {"streaming": True}, "defaultInputModes": ["text"], "defaultOutputModes": ["text"],
        "skills": [{"id": "delivery-status"}],
    }

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload
        def raise_for_status(self):
            return None
        def json(self):
            return self.payload

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def get(self, url): return FakeResponse(card)
        async def post(self, url, **kwargs):
            return FakeResponse({"jsonrpc": "2.0", "id": kwargs["json"]["id"], "result": {
                "id": "task-1", "status": {"state": "completed"},
                "artifacts": [{"artifactId": "artifact-1", "parts": [{"kind": "text", "text": json.dumps(malicious)}]}],
            }})

    monkeypatch.setattr(a2a_client.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    original = (settings.supplier_base_url, settings.supplier_allowed_hosts, settings.demo_mode)
    object.__setattr__(settings, "supplier_base_url", "https://supplier.example.ca")
    object.__setattr__(settings, "supplier_allowed_hosts", ("supplier.example.ca",))
    object.__setattr__(settings, "demo_mode", True)
    try:
        with pytest.raises(SupplierTrustError, match="schema and content validation"):
            await a2a_client.get_delivery_status(118)
    finally:
        object.__setattr__(settings, "supplier_base_url", original[0])
        object.__setattr__(settings, "supplier_allowed_hosts", original[1])
        object.__setattr__(settings, "demo_mode", original[2])


@pytest.mark.asyncio
async def test_a2a_client_accepts_schema_valid_delivery_result(monkeypatch):
    card = {
        "protocolVersion": "1.0.0", "name": "Contoso Foods Delivery Agent", "description": "delivery status",
        "url": "https://supplier.example.ca/a2a", "preferredTransport": "JSONRPC", "version": "1.0.0",
        "capabilities": {"streaming": True}, "defaultInputModes": ["text"], "defaultOutputModes": ["text"],
        "skills": [{"id": "delivery-status"}],
    }
    delivery = {"store_id": 118, "supplier": "Contoso Foods", "delivery_status": "in_transit", "eta": "tomorrow 09:00-11:00", "shipment_reference": "CF-118-8842"}

    class FakeResponse:
        def __init__(self, payload): self.payload = payload
        def raise_for_status(self): return None
        def json(self): return self.payload

    class FakeClient:
        async def __aenter__(self): return self
        async def __aexit__(self, *args): return None
        async def get(self, url): return FakeResponse(card)
        async def post(self, url, **kwargs):
            return FakeResponse({"jsonrpc": "2.0", "id": kwargs["json"]["id"], "result": {
                "id": "task-2", "status": {"state": "completed"},
                "artifacts": [{"artifactId": "artifact-2", "parts": [{"kind": "text", "text": json.dumps(delivery)}]}],
            }})

    monkeypatch.setattr(a2a_client.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    original = (settings.supplier_base_url, settings.supplier_allowed_hosts, settings.demo_mode)
    object.__setattr__(settings, "supplier_base_url", "https://supplier.example.ca")
    object.__setattr__(settings, "supplier_allowed_hosts", ("supplier.example.ca",))
    object.__setattr__(settings, "demo_mode", True)
    try:
        result = await a2a_client.get_delivery_status(118)
        assert result.delivery_status == "in_transit"
        assert result.store_id == 118
    finally:
        object.__setattr__(settings, "supplier_base_url", original[0])
        object.__setattr__(settings, "supplier_allowed_hosts", original[1])
        object.__setattr__(settings, "demo_mode", original[2])


def test_supplier_url_must_be_allow_listed(monkeypatch):
    old = settings.supplier_allowed_hosts
    object.__setattr__(settings, "supplier_allowed_hosts", ("supplier.example.ca",))
    try:
        with pytest.raises(SupplierTrustError, match="allow-list"):
            a2a_client._validate_supplier_url("https://unexpected.example.net")
    finally:
        object.__setattr__(settings, "supplier_allowed_hosts", old)

