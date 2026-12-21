from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass

from store_ops_agent.models import Principal


@dataclass(frozen=True)
class RequestContext:
    principal: Principal
    correlation_id: str


request_context: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def bind_request_context(value: RequestContext) -> Token[RequestContext | None]:
    return request_context.set(value)


def current_request_context() -> RequestContext:
    value = request_context.get()
    if value is None:
        raise RuntimeError("request context is missing")
    return value
