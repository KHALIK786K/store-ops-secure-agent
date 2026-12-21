from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Any

import jwt
from jwt import PyJWKClient

from store_ops_agent.config import settings
from store_ops_agent.models import Principal


class AuthenticationError(Exception):
    pass


class AuthorizationError(Exception):
    pass


def _demo_principal(token: str) -> Principal:
    demo = {}
    if settings.demo_manager_118_token:
        demo[settings.demo_manager_118_token] = Principal("demo-user-118", frozenset({"StoreManager"}), frozenset({"storeops.chat", "inventory.read", "inventory.order"}), 118, claims={"demo": True}, access_token=token)
    if settings.demo_manager_119_token:
        demo[settings.demo_manager_119_token] = Principal("demo-user-119", frozenset({"StoreManager"}), frozenset({"storeops.chat", "inventory.read", "inventory.order"}), 119, claims={"demo": True}, access_token=token)
    if settings.demo_admin_token:
        demo[settings.demo_admin_token] = Principal("demo-platform-admin", frozenset({"PlatformAdmin"}), frozenset({"storeops.chat", "agent.registry"}), None, claims={"demo": True}, access_token=token)
    if token not in demo:
        raise AuthenticationError("The local demo token is not recognized.")
    return demo[token]


def decode_entra_token(token: str, audience: str | None = None, issuer: str | None = None) -> dict[str, Any]:
    expected_issuer = issuer or settings.entra_issuer
    expected_audience = audience or settings.agent_audience
    if not expected_issuer or "<tenant-id>" in expected_issuer:
        raise AuthenticationError("Entra issuer configuration is missing.")
    tenant = settings.entra_tenant_id or expected_issuer.rstrip("/").split("/")[-2]
    jwks_url = f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys"
    try:
        key = PyJWKClient(jwks_url, cache_keys=True, lifespan=300).get_signing_key_from_jwt(token)
        return jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            audience=expected_audience,
            issuer=expected_issuer,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            leeway=30,
        )
    except Exception as exc:
        raise AuthenticationError("The bearer token failed signature or claim validation.") from exc


def principal_from_token(token: str, *, audience: str | None = None) -> Principal:
    if settings.demo_mode:
        return _demo_principal(token)
    claims = decode_entra_token(token, audience=audience)
    scope_values = set(str(claims.get("scp", "")).split())
    scope_values.update(claims.get("roles", []) if isinstance(claims.get("roles"), list) else [])
    roles = frozenset(str(item) for item in claims.get("roles", []) if isinstance(item, str))
    store = claims.get("store_id", claims.get("extension_StoreId"))
    try:
        store_id = int(store) if store is not None else None
    except (TypeError, ValueError):
        store_id = None
    return Principal(
        subject=str(claims.get("oid") or claims["sub"]),
        roles=roles,
        scopes=frozenset(scope_values),
        store_id=store_id,
        claims=claims,
        access_token=token,
    )


def authorize_scopes(principal: Principal, required: set[str]) -> None:
    if not required.issubset(principal.scopes):
        missing = ", ".join(sorted(required - principal.scopes))
        raise AuthorizationError(f"Required permission is missing: {missing}.")


class SlidingWindowRateLimiter:
    def __init__(self, limit: int, window_seconds: int = 60) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, now: float | None = None) -> None:
        moment = time.monotonic() if now is None else now
        entries = self._events[key]
        while entries and entries[0] <= moment - self.window_seconds:
            entries.popleft()
        if len(entries) >= self.limit:
            raise AuthorizationError("Rate limit exceeded. Please wait a moment and try again.")
        entries.append(moment)


class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_seconds: float) -> None:
        self.failure_threshold = failure_threshold
        self.reset_seconds = reset_seconds
        self.failures = 0
        self.opened_at: float | None = None

    def before_call(self) -> None:
        if self.opened_at is not None and time.monotonic() - self.opened_at < self.reset_seconds:
            raise RuntimeError("Inventory tools are temporarily paused after repeated failures.")
        if self.opened_at is not None:
            self.opened_at = None
            self.failures = 0

    def succeeded(self) -> None:
        self.failures = 0
        self.opened_at = None

    def failed(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()
