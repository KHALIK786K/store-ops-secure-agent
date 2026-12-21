from __future__ import annotations

import pytest

from store_ops_agent.guardrails import ToolBlocked, WorkflowToolGuard
from store_ops_agent.security import CircuitBreaker, SlidingWindowRateLimiter


def test_reorder_recommendation_uses_store_threshold(seeded_erp):
    result = seeded_erp.recommend(118, "10442")
    assert result["should_reorder"] is True
    assert result["recommended_quantity"] > 0
    assert seeded_erp.recommend(119, "10442")["should_reorder"] is False


def test_workflow_guard_rejects_malformed_sku():
    with pytest.raises(ToolBlocked, match="SKU format"):
        WorkflowToolGuard().check("validate", None, {"sku": "../../secrets", "quantity": 1})


@pytest.mark.parametrize("quantity", [0, -1, 10001, True, 1.5])
def test_workflow_guard_rejects_invalid_quantity(quantity):
    with pytest.raises(ToolBlocked, match="Quantity"):
        WorkflowToolGuard().check("validate", None, {"sku": "10442", "quantity": quantity})


def test_step_allow_list_blocks_wrong_tool():
    with pytest.raises(ToolBlocked, match="blocked during workflow step"):
        WorkflowToolGuard().check("price", "place_order", {"store_id": 118, "sku": "10442", "quantity": 1})


def test_rate_limit_is_per_key_and_expires():
    limiter = SlidingWindowRateLimiter(limit=2, window_seconds=60)
    limiter.check("user-a", now=10)
    limiter.check("user-a", now=20)
    with pytest.raises(Exception, match="Rate limit"):
        limiter.check("user-a", now=30)
    limiter.check("user-b", now=30)
    limiter.check("user-a", now=71)


def test_circuit_breaker_opens_and_resets(monkeypatch):
    now = {"value": 1.0}
    monkeypatch.setattr("store_ops_agent.security.time.monotonic", lambda: now["value"])
    breaker = CircuitBreaker(failure_threshold=2, reset_seconds=10)
    breaker.failed()
    breaker.failed()
    with pytest.raises(RuntimeError, match="temporarily paused"):
        breaker.before_call()
    now["value"] = 12.0
    breaker.before_call()
    breaker.succeeded()
    assert breaker.failures == 0


@pytest.mark.asyncio
async def test_agent_function_middleware_blocks_tools_outside_allow_list():
    from types import SimpleNamespace
    from store_ops_agent.guardrails import AgentFunctionGuard, ToolBlocked

    async def next_call():
        raise AssertionError("blocked tool must not reach the function")

    context = SimpleNamespace(function=SimpleNamespace(name="place_order"), arguments={"store_id": 118, "sku": "10442", "quantity": 1})
    with pytest.raises(ToolBlocked, match="outside the current agent allow-list"):
        await AgentFunctionGuard()(context, next_call)


@pytest.mark.asyncio
async def test_agent_function_middleware_enforces_call_budget():
    from types import SimpleNamespace
    from store_ops_agent.guardrails import AgentFunctionGuard, ToolBlocked

    async def next_call():
        return None

    guard = AgentFunctionGuard(max_calls=1)
    context = SimpleNamespace(function=SimpleNamespace(name="search_policy_sources"), arguments={"query": "returns"})
    await guard(context, next_call)
    with pytest.raises(ToolBlocked, match="tool-call budget"):
        await guard(context, next_call)


def test_completion_token_budget_reserves_model_output():
    from store_ops_agent.service import RunBudgetExceeded, completion_token_budget

    assert completion_token_budget("x" * 400, "y" * 100, 300) == 175
    with pytest.raises(RunBudgetExceeded, match="too large"):
        completion_token_budget("x" * 1100, "instructions", 300)
