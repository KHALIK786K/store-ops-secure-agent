from __future__ import annotations

import json
from pathlib import Path

import pytest

from store_ops_agent.config import ROOT, settings
from store_ops_agent.erp import MockERP


@pytest.fixture
def seeded_erp(tmp_path: Path) -> MockERP:
    erp = MockERP(str(tmp_path / "test-erp.db"))
    rows = json.loads((ROOT / "data" / "seed" / "inventory.json").read_text(encoding="utf-8"))
    erp.seed_inventory(rows)
    return erp


@pytest.fixture
def temporary_checkpoints(tmp_path: Path):
    old = settings.checkpoint_path
    object.__setattr__(settings, "checkpoint_path", str(tmp_path / "checkpoints"))
    try:
        yield Path(settings.checkpoint_path)
    finally:
        object.__setattr__(settings, "checkpoint_path", old)
