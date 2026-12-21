from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from store_ops_agent.erp import MockERP  # noqa: E402


def main() -> None:
    rows = json.loads((ROOT / "data" / "seed" / "inventory.json").read_text(encoding="utf-8"))
    MockERP().seed_inventory(rows)
    print(f"Loaded {len(rows)} dummy stock records into the local mock ERP.")


if __name__ == "__main__":
    main()
