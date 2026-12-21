from __future__ import annotations

import re
from typing import Any


SKU_PATTERN = re.compile(r"^[0-9A-Z][0-9A-Z-]{2,19}$")
MAX_QUANTITY = 10_000


class ToolBlocked(Exception):
    pass


class WorkflowToolGuard:
    """Step-specific allow-list and argument checks, called immediately before each MCP request."""

    allowed_by_step = {
        "validate": frozenset(),
        "price": frozenset({"get_price"}),
        "order_limit": frozenset(),
        "place": frozenset({"place_order"}),
    }

    def check(self, step: str, tool: str | None, arguments: dict[str, Any]) -> None:
        allowed = self.allowed_by_step.get(step)
        if allowed is None:
            raise ToolBlocked("Unknown workflow step.")
        if tool is not None and tool not in allowed:
            raise ToolBlocked(f"Tool {tool} is blocked during workflow step {step}.")
        if "sku" in arguments and not SKU_PATTERN.fullmatch(str(arguments["sku"])):
            raise ToolBlocked("SKU format is invalid.")
        if "quantity" in arguments:
            quantity = arguments["quantity"]
            if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1 or quantity > MAX_QUANTITY:
                raise ToolBlocked("Quantity must be a whole number between 1 and 10,000.")
        if "store_id" in arguments and (not isinstance(arguments["store_id"], int) or not 1 <= arguments["store_id"] <= 999):
            raise ToolBlocked("Store ID is invalid.")


class AgentFunctionGuard:
    """Microsoft Agent Framework function middleware for model-exposed functions."""

    def __init__(self, max_calls: int = 1) -> None:
        self.max_calls = max_calls
        self.calls = 0

    async def __call__(self, context: Any, call_next: Any) -> None:
        function = context.function
        name = getattr(function, "name", "")
        if name not in {"search_policy_sources"}:
            raise ToolBlocked("This tool is outside the current agent allow-list.")
        arguments = context.arguments if isinstance(context.arguments, dict) else {}
        query = arguments.get("query", "")
        if not isinstance(query, str) or len(query) > 500:
            raise ToolBlocked("Policy search input is invalid.")
        self.calls += 1
        if self.calls > self.max_calls:
            raise ToolBlocked("The policy tool-call budget for this run has been reached.")
        await call_next()
