"""Central settings: Prep Studio and portal URLs, timeouts and local paths.

Order of precedence: environment variable, then cockpit_settings.json (written by the cockpit's
Settings panel), then the defaults below.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
# Where the browser profile, downloaded documents, logs and settings live. On Windows this is
# %LOCALAPPDATA%\IDR-Cockpit: never the program folder, which may sit on a OneDrive-synced Desktop
# (that would copy sign-in cookies and dispute documents to the cloud).
STATE_DIR = Path(os.environ.get("IDR_STATE_DIR") or (
    Path(os.environ["LOCALAPPDATA"]) / "IDR-Cockpit" if os.name == "nt" and os.environ.get("LOCALAPPDATA") else BASE_DIR))
SETTINGS_FILE = STATE_DIR / "cockpit_settings.json"


def _saved() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


_SAVED = _saved()


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or str(_SAVED.get(name) or default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool = False) -> bool:
    return _env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def save_settings(values: dict) -> None:
    """Saves cockpit settings (for example the Prep Studio URL). Takes effect on the next start."""
    data = _saved()
    data.update({k: v for k, v in values.items() if v is not None})
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


# IDR Prep Studio (data source) -------------------------------------------------------------------
# The Prep Studio web app URL (Deploy > Manage deployments > Web app URL, ending in /exec).
PREP_STUDIO_URL = _env("IDR_PREP_STUDIO_URL", "")
PREP_STUDIO_HOSTS = ("script.google.com",)
# Functions the cockpit may call in Prep Studio. Everything else is refused before it is sent.
PREP_STUDIO_FUNCTIONS = ("botHello", "botQueue", "botFillPlan", "botFileChunk", "markFiled")
PREP_STUDIO_API = 1

# Portal ------------------------------------------------------------------------------------------
# The ledger: the IDR portal back end's local database file. Opened read-only. If it is not at this
# path, the cockpit asks the person to choose the file and remembers it.
LEDGER_DB_PATH = Path(_env("IDR_LEDGER_DB", r"C:\idr_portal_db\idr_ledger.db"))

# The portal is asked for at every start (any https website). This is only the last address used,
# offered as the suggestion. The bot fills only on the site entered for the session.
PORTAL_URL = _env("IDR_PORTAL_URL", "")

# Demo pages (no Google account, no portal): the same bot and bridge code runs against them.
DEMO_DIR = BASE_DIR / "demo"
MOCK_PREP_STUDIO_URL = (DEMO_DIR / "mock_prep_studio.html").as_uri()
MOCK_PORTAL_URL = (DEMO_DIR / "mock_idr_portal.html").as_uri()

# Timeouts (milliseconds) -------------------------------------------------------------------------
# Time a person has to sign in (Google for Prep Studio; portal sign-in and MFA) before the bot gives up.
LOGIN_TIMEOUT_MS = _env_int("IDR_LOGIN_TIMEOUT_MS", 5 * 60 * 1000)
NAVIGATION_TIMEOUT_MS = _env_int("IDR_NAVIGATION_TIMEOUT_MS", 60 * 1000)
ACTION_TIMEOUT_MS = _env_int("IDR_ACTION_TIMEOUT_MS", 15 * 1000)
# How long one fallback selector is tried before the next one.
SELECTOR_PROBE_MS = _env_int("IDR_SELECTOR_PROBE_MS", 2 * 1000)
# How often the worker checks the browser while it waits for the person to submit.
OPERATOR_POLL_MS = _env_int("IDR_OPERATOR_POLL_MS", 1000)
# Prep Studio calls (google.script.run) can be slow on a cold start.
STUDIO_CALL_TIMEOUT_MS = _env_int("IDR_STUDIO_CALL_TIMEOUT_MS", 120 * 1000)

# Browser -----------------------------------------------------------------------------------------
SLOW_MO_MS = _env_int("IDR_SLOW_MO_MS", 150)
# Production is always headed. Tests and CI set IDR_HEADLESS=1.
HEADLESS = _env_bool("IDR_HEADLESS", False)
# "chrome" (default): your installed Google Chrome, with the cockpit's own profile folder. Nothing is downloaded.
# "msedge": installed Microsoft Edge (Start IDR Cockpit with Edge.bat sets this). "chromium": Playwright's Chromium (needs `playwright install chromium`).
BROWSER_CHANNEL = _env("IDR_BROWSER_CHANNEL", "chrome").strip().lower()
# Chrome and Edge each get their own cockpit profile folder (their profiles are not interchangeable).
BROWSER_PROFILE_DIR = Path(_env("IDR_BROWSER_PROFILE", str(STATE_DIR / (
    "browser_profile" if BROWSER_CHANNEL == "chrome" else f"browser_profile_{BROWSER_CHANNEL}"))))
# Optional path to a Chromium binary (overrides the channel).
CHROMIUM_EXECUTABLE = _env("IDR_CHROMIUM_EXECUTABLE", "") or None
VIEWPORT = {"width": 1400, "height": 900}
# Chrome's security sandbox stays on. It can only run without it as root on Linux (test containers).
CHROME_SANDBOX = _env_bool("IDR_CHROME_SANDBOX", not (sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0))
# How long to wait for Chrome to accept the cockpit's connection before explaining why not.
LAUNCH_TIMEOUT_MS = _env_int("IDR_LAUNCH_TIMEOUT_MS", 45 * 1000)

# Files -------------------------------------------------------------------------------------------
DATA_DIR = STATE_DIR / "data"
# Documents downloaded from Prep Studio for the dispute being filed. Deleted after Mark as filed.
FILES_DIR = DATA_DIR / "files"
LOG_DIR = STATE_DIR / "logs"
# Activity logs hold no PHI (field keys, statuses and counts only). Older logs are deleted at start.
LOG_RETENTION_DAYS = _env_int("IDR_LOG_RETENTION_DAYS", 90)
MAX_DISPUTE_UPLOAD_MB = _env_int("IDR_MAX_UPLOAD_MB", 500)
