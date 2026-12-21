from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")


def _bool(name: str, default: bool = False) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    demo_mode: bool = _bool("DEMO_MODE", True)
    agent_base_url: str = os.getenv("AGENT_BASE_URL", "http://127.0.0.1:8000")
    mcp_base_url: str = os.getenv("MCP_BASE_URL", "http://127.0.0.1:8001")
    supplier_base_url: str = os.getenv("SUPPLIER_BASE_URL", "http://127.0.0.1:8002")
    supplier_allowed_hosts: tuple[str, ...] = tuple(
        x.strip().lower() for x in os.getenv("SUPPLIER_ALLOWED_HOSTS", "").split(",") if x.strip()
    )
    supplier_delay_seconds: float = float(os.getenv("SUPPLIER_DELAY_SECONDS", "12"))
    supplier_malicious_response: bool = _bool("SUPPLIER_MALICIOUS_RESPONSE")
    database_path: str = os.getenv("DATABASE_PATH", str(ROOT / ".local" / "store-ops.db"))
    checkpoint_path: str = os.getenv("CHECKPOINT_PATH", str(ROOT / ".local" / "checkpoints"))
    audit_log_path: str = os.getenv("AUDIT_LOG_PATH", str(ROOT / ".local" / "audit.jsonl"))
    agent_enabled: bool = _bool("AGENT_ENABLED", True)
    max_run_steps: int = int(os.getenv("MAX_RUN_STEPS", "8"))
    max_run_input_chars: int = int(os.getenv("MAX_RUN_INPUT_CHARS", "2000"))
    max_run_tokens: int = int(os.getenv("MAX_RUN_TOKENS", "1800"))
    mcp_rate_limit_per_minute: int = int(os.getenv("MCP_RATE_LIMIT_PER_MINUTE", "30"))
    mcp_circuit_failures: int = int(os.getenv("MCP_CIRCUIT_FAILURES", "5"))
    mcp_circuit_reset_seconds: int = int(os.getenv("MCP_CIRCUIT_RESET_SECONDS", "20"))
    entra_tenant_id: str = os.getenv("ENTRA_TENANT_ID", "")
    entra_issuer: str = os.getenv("ENTRA_ISSUER", "")
    entra_client_id: str = os.getenv("ENTRA_CLIENT_ID", "")
    entra_client_secret: str = os.getenv("ENTRA_CLIENT_SECRET", "")
    entra_client_certificate_path: str = os.getenv("ENTRA_CLIENT_CERTIFICATE_PATH", "")
    agent_audience: str = os.getenv("AGENT_AUDIENCE", "api://northwind-store-ops-agent")
    mcp_audience: str = os.getenv("MCP_AUDIENCE", "api://northwind-inventory-mcp")
    mcp_resource_url: str = os.getenv("MCP_RESOURCE_URL", "https://inventory.example.ca/mcp")
    mcp_required_scopes: tuple[str, ...] = tuple(
        x.strip() for x in os.getenv("MCP_REQUIRED_SCOPES", "inventory.read,inventory.order").split(",")
    )
    agent_required_scopes: tuple[str, ...] = tuple(
        x.strip() for x in os.getenv("AGENT_REQUIRED_SCOPES", "storeops.chat").split(",")
    )
    foundry_project_endpoint: str = os.getenv("FOUNDRY_PROJECT_ENDPOINT", "")
    foundry_model: str = os.getenv("FOUNDRY_MODEL", "")
    supplier_oauth_tenant_id: str = os.getenv("SUPPLIER_OAUTH_TENANT_ID", "")
    supplier_oauth_client_id: str = os.getenv("SUPPLIER_OAUTH_CLIENT_ID", "")
    supplier_oauth_client_secret: str = os.getenv("SUPPLIER_OAUTH_CLIENT_SECRET", "")
    supplier_oauth_scope: str = os.getenv("SUPPLIER_OAUTH_SCOPE", "api://northwind-supplier-agent/.default")
    supplier_oauth_token_url: str = os.getenv("SUPPLIER_OAUTH_TOKEN_URL", "")
    supplier_issuer: str = os.getenv("SUPPLIER_ISSUER", "")
    supplier_a2a_audience: str = os.getenv("SUPPLIER_A2A_AUDIENCE", "api://northwind-supplier-agent")
    a2a_demo_bearer: str = os.getenv("A2A_DEMO_BEARER", "")
    demo_manager_118_token: str = os.getenv("DEMO_MANAGER_118_TOKEN", "")
    demo_manager_119_token: str = os.getenv("DEMO_MANAGER_119_TOKEN", "")
    demo_admin_token: str = os.getenv("DEMO_ADMIN_TOKEN", "")
    otlp_endpoint: str = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    app_insights_connection_string: str = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "")


settings = Settings()
