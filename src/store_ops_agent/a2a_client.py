from __future__ import annotations

import json
import uuid
from urllib.parse import urlparse

import httpx

from store_ops_agent.config import settings
from store_ops_agent.models import AgentCard, SupplierDeliveryResult


class SupplierTrustError(Exception):
    pass


def _validate_supplier_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ({"https", "http"} if settings.demo_mode else {"https"}):
        raise SupplierTrustError("The supplier endpoint must use HTTPS outside the local demo.")
    if not parsed.hostname or parsed.hostname.lower() not in settings.supplier_allowed_hosts:
        raise SupplierTrustError("The supplier host is not on the configured allow-list.")
    if parsed.username or parsed.password or parsed.fragment:
        raise SupplierTrustError("The supplier URL contains unsupported URL components.")


async def _client_credentials_token() -> str:
    if settings.demo_mode:
        return settings.a2a_demo_bearer
    if not (settings.supplier_oauth_tenant_id and settings.supplier_oauth_client_id and settings.supplier_oauth_client_secret and settings.supplier_oauth_token_url):
        raise SupplierTrustError("Supplier OAuth client-credentials settings are missing.")
    async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
        response = await client.post(settings.supplier_oauth_token_url, data={
            "grant_type": "client_credentials",
            "client_id": settings.supplier_oauth_client_id,
            "client_secret": settings.supplier_oauth_client_secret,
            "scope": settings.supplier_oauth_scope,
        })
        response.raise_for_status()
        token = response.json().get("access_token")
        if not isinstance(token, str) or not token:
            raise SupplierTrustError("The supplier authorization server returned no access token.")
        return token


async def get_delivery_status(store_id: int, supplier: str = "Contoso Foods") -> SupplierDeliveryResult:
    base = settings.supplier_base_url.rstrip("/")
    _validate_supplier_url(base)
    async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=5), follow_redirects=False, trust_env=False) as client:
        card_response = await client.get(base + "/.well-known/agent-card.json")
        card_response.raise_for_status()
        card = AgentCard.model_validate(card_response.json())
        parsed_card = urlparse(card.url)
        parsed_base = urlparse(base)
        if parsed_card.hostname != parsed_base.hostname or parsed_card.port != parsed_base.port:
            raise SupplierTrustError("The supplier Agent Card advertised an endpoint outside the allow-listed host.")
        if parsed_card.scheme != parsed_base.scheme:
            raise SupplierTrustError("The supplier Agent Card changed the approved transport scheme.")
        if card.preferredTransport.upper() != "JSONRPC":
            raise SupplierTrustError("The supplier Agent Card did not advertise the expected JSON-RPC transport.")
        if not any(skill.get("id") == "delivery-status" for skill in card.skills):
            raise SupplierTrustError("The supplier Agent Card did not advertise delivery-status capability.")

        bearer = await _client_credentials_token()
        request_id = str(uuid.uuid4())
        task_message = {
            "messageId": str(uuid.uuid4()),
            "role": "user",
            "parts": [{"kind": "text", "text": json.dumps({"store_id": store_id, "supplier": supplier})}],
        }
        response = await client.post(
            card.url,
            headers={"Authorization": f"Bearer {bearer}"},
            json={"jsonrpc": "2.0", "id": request_id, "method": "message/send", "params": {"message": task_message}},
        )
        response.raise_for_status()
        envelope = response.json()
        if envelope.get("jsonrpc") != "2.0" or str(envelope.get("id")) != request_id:
            raise SupplierTrustError("The supplier returned a mismatched JSON-RPC envelope.")
        if envelope.get("error"):
            raise SupplierTrustError("The supplier task failed. Please use the approved supplier channel.")
        task = envelope.get("result")
        if not isinstance(task, dict) or not isinstance(task.get("status"), dict) or task["status"].get("state") != "completed":
            raise SupplierTrustError("The supplier task result is incomplete.")
        artifacts = task.get("artifacts")
        if not isinstance(artifacts, list) or len(artifacts) != 1:
            raise SupplierTrustError("The supplier response did not contain one expected result artifact.")
        parts = artifacts[0].get("parts") if isinstance(artifacts[0], dict) else None
        if not isinstance(parts, list) or len(parts) != 1 or not isinstance(parts[0].get("text"), str):
            raise SupplierTrustError("The supplier result artifact had an unexpected shape.")
        try:
            payload = json.loads(parts[0]["text"])
            result = SupplierDeliveryResult.model_validate(payload)
            if result.store_id != store_id or result.supplier.lower() != supplier.lower():
                raise ValueError("Supplier response does not match the requested store and supplier.")
            return result
        except Exception as exc:
            raise SupplierTrustError("The supplier response failed schema and content validation.") from exc
