"""Shared fixtures. Tests use the local demo Prep Studio and demo portal only, with temp browser profiles."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from models import FillPlan  # noqa: E402

DEMO = json.loads((config.DEMO_DIR / "prep_studio_demo.json").read_text(encoding="utf-8"))
OPEN_DISPUTES = [d for d, p in DEMO["plans"].items() if not p["notOpen"]]


@pytest.fixture(scope="session")
def demo() -> dict:
    return DEMO


@pytest.fixture
def plan_of():
    return lambda dispute_id: FillPlan.model_validate(DEMO["plans"][dispute_id])


@pytest.fixture(autouse=True)
def private_settings(tmp_path, monkeypatch):
    """Tests never write cockpit_settings.json in the project folder."""
    monkeypatch.setattr(config, "SETTINGS_FILE", tmp_path / "cockpit_settings.json")
