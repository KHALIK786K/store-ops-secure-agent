from __future__ import annotations

import json
from pathlib import Path

from store_ops_agent.service import classify_intent


def test_twenty_case_golden_intent_and_route_set():
    cases = json.loads((Path(__file__).parent / "golden_cases.json").read_text(encoding="utf-8"))
    assert len(cases) >= 20
    correct = sum(classify_intent(case["query"]) == case["expected_intent"] for case in cases)
    assert correct == len(cases)
    seed_path = Path(__file__).parents[2] / "data" / "seed" / "inventory.json"
    prices = {row["sku"]: row["unit_price_cents"] for row in json.loads(seed_path.read_text(encoding="utf-8")) if row["store_id"] == 118}
    import re
    def route_for(query: str) -> list[str]:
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
        quantity, sku = int(match.group(1).replace(",", "")), match.group(2).upper()
        if quantity < 1 or quantity > 10_000 or sku not in prices:
            return []
        return ["get_price"] if quantity * prices[sku] > 1_000_000 else ["get_price", "place_order"]
    route_correct = sum(route_for(case["query"]) == case["expected_tools"] for case in cases)
    assert route_correct == len(cases)
