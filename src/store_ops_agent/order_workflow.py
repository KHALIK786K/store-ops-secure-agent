from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from agent_framework import Executor, FileCheckpointStorage, WorkflowBuilder, WorkflowContext, handler

from store_ops_agent.audit import audit, user_ref
from store_ops_agent.config import ROOT, settings
from store_ops_agent.context import current_request_context
from store_ops_agent.guardrails import WorkflowToolGuard
from store_ops_agent.mcp_client import InventoryGateway


def make_idempotency_key(subject: str, request_id: str) -> str:
    return hashlib.sha256(f"{subject}:{request_id}".encode("utf-8")).hexdigest()


def load_workflow_spec() -> dict[str, Any]:
    import yaml
    path = ROOT / "config" / "order-workflow.yaml"
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    if spec.get("steps") != ["validate", "price", "order_limit", "place", "confirm"]:
        raise RuntimeError("The declared order workflow is not the supported safe sequence.")
    return spec


class OrderExecutors:
    def __init__(self, gateway: InventoryGateway, journal_erp=None, workflow_name: str = "store-order-v1") -> None:
        self.gateway = gateway
        if journal_erp is None:
            from store_ops_agent.erp import MockERP
            journal_erp = MockERP()
        self.journal_erp = journal_erp
        self.guard = WorkflowToolGuard()
        self.workflow_spec = load_workflow_spec()
        self.workflow_name = workflow_name
        self.checkpoint_path = Path(settings.checkpoint_path)
        self.checkpoint_path.mkdir(parents=True, exist_ok=True)
        self.checkpoint_storage = FileCheckpointStorage(str(self.checkpoint_path))

    def _save(self, state: dict[str, Any], stage: str) -> None:
        # The durable journal intentionally contains business IDs and results only.
        # Access tokens are held in a request-scoped ContextVar and never checkpointed.
        safe = {key: value for key, value in state.items() if key not in {"access_token", "token", "authorization"}}
        self.journal_erp.save_journal(state["idempotency_key"], stage, safe)

    def build(self):
        gateway, guard = self.gateway, self.guard

        class ValidateOrder(Executor):
            def __init__(self) -> None:
                super().__init__(id="validate_order")

            @handler
            async def run(self, state: dict[str, Any], ctx: WorkflowContext[Any]) -> None:
                guard.check("validate", None, state)
                if not re.fullmatch(r"[0-9A-Z][0-9A-Z-]{2,19}", state["sku"]):
                    raise ValueError("SKU format is invalid.")
                if not isinstance(state["quantity"], int) or isinstance(state["quantity"], bool) or not 1 <= state["quantity"] <= 10_000:
                    raise ValueError("Quantity must be a whole number between 1 and 10,000.")
                state["stage"] = "validated"
                self_owner._save(state, "validated")
                await ctx.send_message(state)

        self_owner = self

        class PriceOrder(Executor):
            def __init__(self) -> None:
                super().__init__(id="price_order")

            @handler
            async def run(self, state: dict[str, Any], ctx: WorkflowContext[Any]) -> None:
                guard.check("price", "get_price", state)
                price = await gateway.call("get_price", {"store_id": state["store_id"], "sku": state["sku"], "correlation_id": state["correlation_id"]})
                state["unit_price_cents"] = int(price["unit_price_cents"])
                state["total_cents"] = state["unit_price_cents"] * state["quantity"]
                state["stage"] = "priced"
                self_owner._save(state, "priced")
                audit(event="workflow.step.price", principal=current_request_context().principal, correlation_id=state["correlation_id"], arguments={"store_id": state["store_id"], "sku": state["sku"], "quantity": state["quantity"], "total_cents": state["total_cents"]}, result="priced", decision="allowed")
                await ctx.send_message(state)

        class CheckOrderLimit(Executor):
            def __init__(self) -> None:
                super().__init__(id="check_order_limit")

            @handler
            async def run(self, state: dict[str, Any], ctx: WorkflowContext[Any]) -> None:
                guard.check("order_limit", None, state)
                if state["total_cents"] > 1_000_000:
                    state["stage"] = "rejected"
                    state["reason"] = f"This order would cost CAD ${state['total_cents'] / 100:,.2f}, above the CAD $10,000.00 per-order limit. No order was placed."
                    self_owner._save(state, "rejected")
                    audit(event="workflow.decision.order_limit", principal=current_request_context().principal, correlation_id=state["correlation_id"], arguments={"store_id": state["store_id"], "sku": state["sku"], "quantity": state["quantity"], "total_cents": state["total_cents"]}, result="rejected", decision="limit_exceeded")
                    await ctx.yield_output(state)
                    return
                state["stage"] = "limit_passed"
                self_owner._save(state, "limit_passed")
                audit(event="workflow.decision.order_limit", principal=current_request_context().principal, correlation_id=state["correlation_id"], arguments={"total_cents": state["total_cents"]}, result="allowed", decision="within_limit")
                await ctx.send_message(state)

        class PlaceOrder(Executor):
            def __init__(self) -> None:
                super().__init__(id="place_order")

            @handler
            async def run(self, state: dict[str, Any], ctx: WorkflowContext[Any]) -> None:
                guard.check("place", "place_order", state)
                order = await gateway.call("place_order", {"store_id": state["store_id"], "sku": state["sku"], "quantity": state["quantity"], "idempotency_key": state["idempotency_key"], "correlation_id": state["correlation_id"]})
                state["order"] = order
                state["stage"] = "placed"
                self_owner._save(state, "placed")
                audit(event="workflow.step.place", principal=current_request_context().principal, correlation_id=state["correlation_id"], arguments={"store_id": state["store_id"], "sku": state["sku"], "quantity": state["quantity"], "idempotency_key": "sha256"}, result="replayed" if order.get("replayed") else "placed", decision="allowed")
                await ctx.send_message(state)

        class ConfirmOrder(Executor):
            def __init__(self) -> None:
                super().__init__(id="confirm_order")

            @handler
            async def run(self, state: dict[str, Any], ctx: WorkflowContext[Any]) -> None:
                state["stage"] = "confirmed"
                self_owner._save(state, "confirmed")
                await ctx.yield_output(state)

        validate = ValidateOrder()
        price = PriceOrder()
        limit = CheckOrderLimit()
        place = PlaceOrder()
        confirm = ConfirmOrder()
        builder = WorkflowBuilder(name=self.workflow_name, start_executor=validate, checkpoint_storage=self.checkpoint_storage)
        builder.add_edge(validate, price)
        builder.add_edge(price, limit)
        builder.add_edge(limit, place)
        builder.add_edge(place, confirm)
        return builder.build()


class OrderWorkflow:
    def __init__(self, gateway: InventoryGateway, journal_erp=None, workflow_name: str = "store-order-v1") -> None:
        self.executors = OrderExecutors(gateway, journal_erp, workflow_name)
        self.workflow = self.executors.build()

    async def run(self, *, store_id: int, sku: str, quantity: int, request_id: str, correlation_id: str) -> dict[str, Any]:
        context = current_request_context()
        key = make_idempotency_key(context.principal.subject, request_id)
        journal = self.executors.journal_erp.get_journal(key)
        existing_order = self.executors.journal_erp.get_order_by_key(key)
        if existing_order is not None:
            return {"stage": "confirmed", "order": {**existing_order, "replayed": True}, "idempotency_key": key, "correlation_id": correlation_id}
        if journal and journal["stage"] == "rejected":
            return journal["state"]
        initial_state = {
            "store_id": store_id,
            "sku": sku,
            "quantity": quantity,
            "request_id": request_id,
            "idempotency_key": key,
            "correlation_id": correlation_id,
            "stage": "created",
        }
        latest = await self.executors.checkpoint_storage.get_latest(workflow_name=self.workflow.name)
        if latest is None:
            self.executors._save(initial_state, "created")
            run = await self.workflow.run(initial_state)
        else:
            run = await self.workflow.run(checkpoint_id=latest.checkpoint_id, checkpoint_storage=self.executors.checkpoint_storage)
        outputs = run.get_outputs()
        if not outputs:
            journal = self.executors.journal_erp.get_journal(key)
            if journal and journal["state"].get("stage") in {"rejected", "confirmed"}:
                return journal["state"]
            raise RuntimeError("The order workflow ended without a result.")
        return outputs[-1]

