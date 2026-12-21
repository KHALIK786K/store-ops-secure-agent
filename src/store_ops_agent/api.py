from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse

from store_ops_agent.audit import audit
from store_ops_agent.config import ROOT, settings
from store_ops_agent.models import ChatRequest, Principal
from store_ops_agent.security import AuthenticationError, AuthorizationError, authorize_scopes, principal_from_token
from store_ops_agent.service import RunBudgetExceeded, classify_intent, service

app = FastAPI(title="Northwind Store Operations Assistant", docs_url=None, redoc_url=None)
_CORRELATION = re.compile(r"^[a-zA-Z0-9._-]{1,80}$")


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer authentication is required.", headers={"WWW-Authenticate": "Bearer"})
    return authorization[7:]


def get_principal(authorization: str | None = Header(default=None)) -> Principal:
    token = _bearer(authorization)
    try:
        principal = principal_from_token(token, audience=settings.agent_audience)
        authorize_scopes(principal, set(settings.agent_required_scopes))
        return principal
    except AuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc), headers={"WWW-Authenticate": "Bearer error=\"invalid_token\""}) from exc
    except AuthorizationError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_admin:
        raise HTTPException(status_code=403, detail="A platform admin role is required.")
    return principal


def require_manager(principal: Principal = Depends(get_principal)) -> Principal:
    if not principal.is_manager:
        raise HTTPException(status_code=403, detail="A store manager role is required.")
    return principal


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "northwind-store-ops-agent"}


@app.get("/demo-identities")
async def demo_identities(request: Request) -> dict[str, Any]:
    if not settings.demo_mode or request.client is None or request.client.host not in {"127.0.0.1", "::1", "localhost", "testclient"}:
        raise HTTPException(status_code=404, detail="Demo identities are unavailable.")
    if not all((settings.demo_manager_118_token, settings.demo_manager_119_token, settings.demo_admin_token, settings.a2a_demo_bearer)):
        raise HTTPException(status_code=503, detail="Run scripts/init_local_demo.py before starting the demo.")
    return {"identities": {
        "manager118": {"label": "Store manager · Store 118", "token": settings.demo_manager_118_token},
        "manager119": {"label": "Store manager · Store 119", "token": settings.demo_manager_119_token},
        "platformAdmin": {"label": "Platform admin", "token": settings.demo_admin_token},
    }}


@app.get("/")
async def home():
    return FileResponse(ROOT / "src" / "store_ops_agent" / "static" / "index.html")


@app.post("/api/chat")
async def chat(
    payload: ChatRequest,
    principal: Principal = Depends(get_principal),
    x_correlation_id: str | None = Header(default=None),
) -> dict[str, Any]:
    correlation_id = x_correlation_id if x_correlation_id and _CORRELATION.fullmatch(x_correlation_id) else str(uuid.uuid4())
    request_id = payload.request_id if payload.request_id and _CORRELATION.fullmatch(payload.request_id) else str(uuid.uuid4())
    try:
        result = await service.chat(payload.message, principal, correlation_id=correlation_id, request_id=request_id)
        status = result.get("data", {}).get("status", "completed")
        audit(event="agent.run", principal=principal, correlation_id=correlation_id, arguments={"intent": classify_intent(payload.message), "request_id": "opaque"}, result=status, decision="handled")
        return {**result, "correlation_id": correlation_id}
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RunBudgetExceeded as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail="The request could not be completed safely. Please try again or use the approved store system.") from exc


@app.get("/admin/registry")
async def registry(principal: Principal = Depends(require_admin)) -> dict[str, Any]:
    service._ensure_registry()
    return {"agents": service.erp.registry_state()}


@app.post("/admin/register")
async def register_agent(payload: dict[str, Any], principal: Principal = Depends(require_admin)) -> dict[str, str]:
    required = {"agent_id", "display_name", "owner", "sponsor"}
    if not required.issubset(payload) or any(not isinstance(payload.get(key), str) or not payload[key].strip() for key in required):
        raise HTTPException(status_code=400, detail="agent_id, display_name, owner, and sponsor are required.")
    agent_id = payload["agent_id"].strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,63}", agent_id):
        raise HTTPException(status_code=400, detail="agent_id must be a lowercase identifier.")
    service.erp.register_agent(agent_id, payload["display_name"].strip(), payload["owner"].strip(), payload["sponsor"].strip(), enabled=bool(payload.get("enabled", True)))
    correlation_id = str(uuid.uuid4())
    audit(event="admin.agent.register", principal=principal, correlation_id=correlation_id, arguments={"agent_id": agent_id, "owner": payload["owner"], "sponsor": payload["sponsor"]}, result="registered", decision="platform_admin")
    return {"status": "registered", "agent_id": agent_id, "correlation_id": correlation_id}


@app.post("/admin/{agent_id}/disable")
async def disable_agent(agent_id: str, principal: Principal = Depends(require_admin)) -> dict[str, str]:
    found = service.erp.set_agent_enabled(agent_id, False)
    if not found:
        raise HTTPException(status_code=404, detail="Agent was not found in the local registry.")
    correlation_id = str(uuid.uuid4())
    audit(event="admin.agent.disable", principal=principal, correlation_id=correlation_id, arguments={"agent_id": agent_id}, result="disabled", decision="kill_switch")
    return {"status": "disabled", "agent_id": agent_id, "correlation_id": correlation_id}


@app.post("/admin/{agent_id}/enable")
async def enable_agent(agent_id: str, principal: Principal = Depends(require_admin)) -> dict[str, str]:
    found = service.erp.set_agent_enabled(agent_id, True)
    if not found:
        raise HTTPException(status_code=404, detail="Agent was not found in the local registry.")
    correlation_id = str(uuid.uuid4())
    audit(event="admin.agent.enable", principal=principal, correlation_id=correlation_id, arguments={"agent_id": agent_id}, result="enabled", decision="platform_admin")
    return {"status": "enabled", "agent_id": agent_id, "correlation_id": correlation_id}


@app.get("/admin/audit")
async def audit_events(
    correlation_id: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_admin),
) -> dict[str, Any]:
    path = Path(settings.audit_log_path)
    if not path.exists():
        return {"events": []}
    records = []
    with path.open(encoding="utf-8") as source:
        for line in source:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if correlation_id is None or record.get("correlation_id") == correlation_id:
                records.append(record)
    return {"events": records[-limit:]}

