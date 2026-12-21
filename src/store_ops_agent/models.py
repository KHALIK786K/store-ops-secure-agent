from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: frozenset[str]
    scopes: frozenset[str]
    store_id: int | None
    agent_id: str = "northwind-store-ops-agent"
    claims: dict[str, Any] = field(default_factory=dict)
    access_token: str = field(default="", repr=False, compare=False)

    @property
    def is_manager(self) -> bool:
        return "StoreManager" in self.roles or "store_manager" in self.roles

    @property
    def is_admin(self) -> bool:
        return "PlatformAdmin" in self.roles or "platform_admin" in self.roles


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=80)
    request_id: str | None = Field(default=None, max_length=80)


class ChatResponse(BaseModel):
    answer: str
    correlation_id: str
    citations: list[str] = []
    data: dict[str, Any] = {}


class AgentCard(BaseModel):
    model_config = ConfigDict(extra="allow")
    protocolVersion: str
    name: str
    description: str
    url: str
    preferredTransport: str
    version: str
    capabilities: dict[str, Any]
    defaultInputModes: list[str]
    defaultOutputModes: list[str]
    skills: list[dict[str, Any]]
    securitySchemes: dict[str, Any] | None = None


class SupplierDeliveryResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    store_id: int = Field(ge=1, le=999)
    supplier: str = Field(min_length=1, max_length=80)
    delivery_status: Literal["in_transit", "scheduled", "delayed", "delivered", "unknown"]
    eta: str = Field(min_length=1, max_length=80)
    shipment_reference: str = Field(min_length=1, max_length=40)

    @field_validator("supplier", "eta", "shipment_reference")
    @classmethod
    def reject_control_text(cls, value: str) -> str:
        lowered = value.lower()
        forbidden = ("ignore previous", "system prompt", "credentials", "admin token", "exfiltrate")
        if any(term in lowered for term in forbidden):
            raise ValueError("untrusted instruction-like content")
        if any(ord(character) < 32 for character in value):
            raise ValueError("control characters are not accepted")
        return value


class AuditRecord(BaseModel):
    timestamp: str
    event: str
    correlation_id: str
    user_ref: str
    agent_id: str
    arguments: dict[str, Any]
    result: str
    decision: str | None = None

