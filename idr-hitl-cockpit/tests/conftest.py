"""Shared fixtures. Tests run against the local mock form only, with a temp browser profile."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import config  # noqa: E402
from scripts import make_sample_cases  # noqa: E402


@pytest.fixture(scope="session")
def sample_xlsx(tmp_path_factory) -> Path:
    """sample_cases.xlsx copied (with its docs) into a temp folder, so tests never change the real one."""
    if not config.SAMPLE_CASES_PATH.exists():
        make_sample_cases.main()
    folder = tmp_path_factory.mktemp("queue")
    shutil.copy(config.SAMPLE_CASES_PATH, folder / "sample_cases.xlsx")
    shutil.copytree(config.SAMPLE_DOCS_DIR, folder / "sample_docs")
    return folder / "sample_cases.xlsx"


@pytest.fixture
def mock_url():
    def build(login_delay_ms: int = 300) -> str:
        return f"{config.MOCK_PORTAL_URL}?loginDelay={login_delay_ms}"
    return build
