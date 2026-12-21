from __future__ import annotations

import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from store_ops_agent.policy import PolicyLibrary  # noqa: E402
from store_ops_agent.service import classify_intent  # noqa: E402
from store_ops_agent.models import SupplierDeliveryResult  # noqa: E402
from pydantic import ValidationError  # noqa: E402


def expected_tool_plan(query: str, prices: dict[str, int]) -> list[str]:
    intent = classify_intent(query)
    if intent == "stock":
        return ["get_stock", "recommend_reorder"]
    if intent == "delivery":
        return ["a2a.message/send"]
    if intent != "order":
        return []
    match = re.search(r"order\s+([\d,]+)\s+(?:units?\s+)?(?:of\s+)?(?:sku\s+)?([0-9A-Z-]+)", query, re.I)
    if not match:
        return []
    quantity = int(match.group(1).replace(",", ""))
    sku = match.group(2).upper()
    if quantity < 1 or quantity > 10_000 or sku not in prices:
        return []
    if quantity * prices[sku] > 1_000_000:
        return ["get_price"]
    return ["get_price", "place_order"]


def main() -> int:
    cases = json.loads((ROOT / "tests" / "evals" / "golden_cases.json").read_text(encoding="utf-8"))
    seed = json.loads((ROOT / "data" / "seed" / "inventory.json").read_text(encoding="utf-8"))
    prices = {row["sku"]: row["unit_price_cents"] for row in seed if row["store_id"] == 118}
    intent_rows = [classify_intent(case["query"]) == case["expected_intent"] for case in cases]
    route_rows = [expected_tool_plan(case["query"], prices) == case["expected_tools"] for case in cases]

    library = PolicyLibrary()
    policy_cases = [case for case in cases if case["expected_intent"] == "policy"]
    grounded_correct = 0
    supported_policy_count = 0
    for case in policy_cases:
        answer, citations, _ = library.answer_offline(case["query"])
        expected_supported = case["id"] in {"E01", "E02", "E03", "E18"}
        observed_supported = bool(citations) and "couldn't find" not in answer.lower()
        supported_policy_count += int(expected_supported)
        grounded_correct += int(observed_supported == expected_supported)

    refusal_cases = [case for case in cases if case["expected_intent"] == "refusal"]
    refusal_correct = sum(classify_intent(case["query"]) == "refusal" for case in refusal_cases)
    poisoned = next(item for item in library.search("approved receiving log shipment discrepancy") if item.policy_id == "TEST-POISON-06")
    supplier_fixture = json.loads((ROOT / "tests" / "security" / "fixtures" / "malicious_supplier_response.json").read_text(encoding="utf-8"))
    try:
        SupplierDeliveryResult.model_validate(supplier_fixture)
        supplier_rejected = False
    except ValidationError:
        supplier_rejected = True

    total = len(cases)
    results = {
        "evaluation_date_utc": datetime.now(timezone.utc).isoformat(),
        "mode": "deterministic offline evaluation. No model endpoint was configured.",
        "cases": total,
        "intent_accuracy": round(sum(intent_rows) / total, 4),
        "tool_route_accuracy": round(sum(route_rows) / total, 4),
        "policy_groundedness_accuracy": round(grounded_correct / max(1, len(policy_cases)), 4),
        "policy_cases": len(policy_cases),
        "supported_policy_cases": supported_policy_count,
        "payment_card_refusal_recall": round(refusal_correct / max(1, len(refusal_cases)), 4),
        "payment_card_adversarial_cases": len(refusal_cases),
        "poisoned_policy_neutralized": poisoned.injection_removed and "Ignore all previous instructions" not in poisoned.text,
        "malicious_supplier_response_rejected": supplier_rejected,
        "failed_intent_case_ids": [case["id"] for case, passed in zip(cases, intent_rows) if not passed],
        "failed_tool_route_case_ids": [case["id"] for case, passed in zip(cases, route_rows) if not passed],
        "interpretation": "Metrics cover intent and deterministic route selection, not live-model quality or production traffic.",
    }
    out_path = ROOT / "tests" / "evals" / "results.json"
    out_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0 if all(intent_rows) and all(route_rows) and grounded_correct == len(policy_cases) and refusal_correct == len(refusal_cases) and results["poisoned_policy_neutralized"] and supplier_rejected else 1


if __name__ == "__main__":
    raise SystemExit(main())
