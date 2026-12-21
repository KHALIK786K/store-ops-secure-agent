from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from opentelemetry import trace

from store_ops_agent.config import settings
from store_ops_agent.models import Principal

_lock = threading.Lock()


def user_ref(principal: Principal) -> str:
    return hashlib.sha256(principal.subject.encode("utf-8")).hexdigest()[:16]


def _safe_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _safe_value(v) for k, v in value.items() if str(k).lower() not in {"token", "access_token", "authorization", "email", "name", "subject", "owner", "sponsor", "display_name"}}
    if isinstance(value, (list, tuple)):
        return [_safe_value(item) for item in value[:20]]
    if isinstance(value, str):
        return value[:160]
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:160]


def audit(
    *,
    event: str,
    principal: Principal,
    correlation_id: str,
    arguments: dict[str, Any] | None = None,
    result: str = "ok",
    decision: str | None = None,
) -> None:
    path = Path(settings.audit_log_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    span = trace.get_current_span()
    context = span.get_span_context()
    trace_id = f"{context.trace_id:032x}" if context.is_valid else None
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "correlation_id": correlation_id,
        "trace_id": trace_id,
        "user_ref": user_ref(principal),
        "agent_id": principal.agent_id,
        "arguments": _safe_value(arguments or {}),
        "result": result[:160],
        "decision": decision,
    }
    with _lock, path.open("a", encoding="utf-8") as output:
        output.write(json.dumps(record, separators=(",", ":")) + "\n")
