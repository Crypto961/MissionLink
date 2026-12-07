"""Central settings: portal URLs, timeouts and local paths. Override any value with an env var."""
from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# Portal ------------------------------------------------------------------------------------------
# IDR Gateway home. Set IDR_PORTAL_URL to the exact "Start a Dispute" page you record with codegen.
PORTAL_URL = _env("IDR_PORTAL_URL", "https://nsa-idr.cms.gov/")
# Hosts the bot may open. file:// (the local mock) is always allowed.
ALLOWED_PORTAL_HOSTS = tuple(
    h.strip().lower() for h in _env("IDR_ALLOWED_HOSTS", "nsa-idr.cms.gov").split(",") if h.strip()
)
MOCK_PORTAL_PATH = BASE_DIR / "tests" / "mock_idr_portal.html"
MOCK_PORTAL_URL = MOCK_PORTAL_PATH.as_uri()

# Timeouts (milliseconds) -------------------------------------------------------------------------
# Time a person has to sign in and finish MFA before the form must appear.
LOGIN_TIMEOUT_MS = _env_int("IDR_LOGIN_TIMEOUT_MS", 5 * 60 * 1000)
NAVIGATION_TIMEOUT_MS = _env_int("IDR_NAVIGATION_TIMEOUT_MS", 60 * 1000)
ACTION_TIMEOUT_MS = _env_int("IDR_ACTION_TIMEOUT_MS", 15 * 1000)
# How long one fallback selector is tried before the next one.
SELECTOR_PROBE_MS = _env_int("IDR_SELECTOR_PROBE_MS", 2 * 1000)
# How often the operator wait loop checks whether the page was submitted or closed.
OPERATOR_POLL_MS = _env_int("IDR_OPERATOR_POLL_MS", 1000)
# The portal ends an idle session after 60 minutes; we warn before that.
PORTAL_SESSION_MINUTES = _env_int("IDR_PORTAL_SESSION_MINUTES", 60)

# Browser -----------------------------------------------------------------------------------------
BROWSER_PROFILE_DIR = Path(_env("IDR_BROWSER_PROFILE", str(BASE_DIR / "browser_profile")))
SLOW_MO_MS = _env_int("IDR_SLOW_MO_MS", 150)
# Production is always headed. Tests and CI set IDR_HEADLESS=1.
HEADLESS = _env_bool("IDR_HEADLESS", False)
# Optional path to a Chromium binary (when `playwright install` is not available).
CHROMIUM_EXECUTABLE = _env("IDR_CHROMIUM_EXECUTABLE", "") or None
VIEWPORT = {"width": 1400, "height": 900}

# Files -------------------------------------------------------------------------------------------
SAMPLE_CASES_PATH = BASE_DIR / "sample_cases.xlsx"
SAMPLE_DOCS_DIR = BASE_DIR / "sample_docs"
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"
# Portal limit for all files in one dispute.
MAX_DISPUTE_UPLOAD_MB = _env_int("IDR_MAX_UPLOAD_MB", 500)
ALLOWED_DOC_SUFFIXES = (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".doc", ".docx")
