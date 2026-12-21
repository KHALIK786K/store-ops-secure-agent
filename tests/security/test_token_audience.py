from __future__ import annotations

import pytest

from store_ops_agent import security
from store_ops_agent.config import settings


def test_mcp_jwt_validation_requires_configured_issuer_audience_and_signature(monkeypatch):
    observed = {}

    class FakeKey:
        key = "verified-test-public-key"

    class FakeJwkClient:
        def __init__(self, url, **kwargs):
            observed["jwks_url"] = url
        def get_signing_key_from_jwt(self, token):
            observed["token"] = token
            return FakeKey()

    def fake_decode(token, key, **kwargs):
        observed.update(kwargs)
        return {"sub": "manager-118", "iss": "https://login.microsoftonline.com/test-tenant/v2.0", "aud": "api://northwind-inventory-mcp", "exp": 9999999999, "iat": 100}

    old = (settings.entra_tenant_id, settings.entra_issuer)
    object.__setattr__(settings, "entra_tenant_id", "test-tenant")
    object.__setattr__(settings, "entra_issuer", "https://login.microsoftonline.com/test-tenant/v2.0")
    monkeypatch.setattr(security, "PyJWKClient", FakeJwkClient)
    monkeypatch.setattr(security.jwt, "decode", fake_decode)
    try:
        claims = security.decode_entra_token("signed-jwt", audience="api://northwind-inventory-mcp")
        assert claims["aud"] == "api://northwind-inventory-mcp"
        assert observed["jwks_url"] == "https://login.microsoftonline.com/test-tenant/discovery/v2.0/keys"
        assert observed["audience"] == "api://northwind-inventory-mcp"
        assert observed["issuer"] == "https://login.microsoftonline.com/test-tenant/v2.0"
        assert observed["algorithms"] == ["RS256"]
        assert observed["options"]["require"] == ["exp", "iat", "iss", "aud", "sub"]
    finally:
        object.__setattr__(settings, "entra_tenant_id", old[0])
        object.__setattr__(settings, "entra_issuer", old[1])
