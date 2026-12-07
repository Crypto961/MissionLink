"""Why Chrome did not start for the cockpit, in plain words. Also `python cockpit.py --check`.

Reads only local things: Chrome's install folders, its policy keys in the Windows registry, and the
cockpit profile folder. Nothing is sent anywhere.
"""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import Optional

import config

POLICY_KEYS = (r"SOFTWARE\Policies\Google\Chrome",)
# Policies that stop a program from controlling Chrome, and what each value means.
BLOCKING = {
    "RemoteDebuggingAllowed": (0, "your organization's Chrome policy RemoteDebuggingAllowed = 0 (programs may not control Chrome)"),
    "DeveloperToolsAvailability": (2, "your organization's Chrome policy DeveloperToolsAvailability = 2 (developer tools blocked)"),
}


def chrome_paths() -> list[Path]:
    if os.name != "nt":
        return [p for p in (Path("/usr/bin/google-chrome"), Path("/opt/google/chrome/chrome")) if p.exists()]
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    return [p for r in roots if r for p in [Path(r) / "Google" / "Chrome" / "Application" / "chrome.exe"] if p.exists()]


def chrome_version() -> str:
    if os.name != "nt":
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Google\Chrome\BLBeacon") as k:
            return str(winreg.QueryValueEx(k, "version")[0])
    except OSError:
        return ""


def chrome_policies() -> dict[str, object]:
    """Chrome policies set on this PC by IT (registry). Cloud-managed policies may not show here."""
    out: dict[str, object] = {}
    if os.name != "nt":
        return out
    import winreg
    for hive, hive_name in ((winreg.HKEY_LOCAL_MACHINE, "HKLM"), (winreg.HKEY_CURRENT_USER, "HKCU")):
        for path in POLICY_KEYS:
            try:
                with winreg.OpenKey(hive, path) as key:
                    i = 0
                    while True:
                        try:
                            name, value, _ = winreg.EnumValue(key, i)
                        except OSError:
                            break
                        out[f"{name}"] = value
                        i += 1
            except OSError:
                continue
    return out


def blocking_policies(policies: Optional[dict] = None) -> list[str]:
    policies = chrome_policies() if policies is None else policies
    return [text for name, (bad, text) in BLOCKING.items() if name in policies and int(policies[name]) == bad]


def explain_launch_failure(exc: Exception, profile_dir: Path) -> str:
    raw = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    channel = config.BROWSER_CHANNEL
    name = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}.get(channel, "the browser")
    if channel == "chrome" and not config.CHROMIUM_EXECUTABLE and os.name == "nt" and not chrome_paths():
        return "Google Chrome is not installed on this PC. Install Chrome, then start the cockpit again."
    blocked = blocking_policies() if channel == "chrome" else []
    if blocked:
        return ("Chrome opened, but it does not let the cockpit control it: " + "; ".join(blocked) + ". "
                "This is a security setting from your IT / Google Workspace admin, so the cockpit cannot work in Chrome "
                "on this PC until IT allows it for the cockpit (or tells you which browser to use instead). "
                "Double-click 'Check this PC.bat' and send IT the report.")
    if "Timeout" in raw or "timed out" in raw.lower():
        return (f"{name} opened but did not accept the cockpit's connection within {config.LAUNCH_TIMEOUT_MS // 1000} seconds "
                "(it stays on a blank page). The usual cause on work PCs is a Chrome policy from IT that blocks programs from "
                "controlling Chrome; it can be set from the Google Admin console, so it may not show on this PC. "
                "Double-click 'Check this PC.bat' and send the report to IT. Also close any other cockpit window first.")
    if ("user data directory is already in use" in raw.lower() or "existing browser session" in raw.lower()
            or "has been closed" in raw.lower()):
        return explain_disconnect(profile_dir)
    return f"Could not open {name}: {raw}"


def report() -> str:
    lines = ["IDR Cockpit check (local only; nothing is sent anywhere)", ""]
    lines.append(f"Windows/OS: {platform.platform()}")
    lines.append(f"Python: {sys.version.split()[0]}")
    try:
        from importlib.metadata import version
        lines.append(f"Playwright: {version('playwright')}")
    except Exception:
        lines.append("Playwright: not installed")
    paths = chrome_paths()
    lines.append(f"Google Chrome: {', '.join(map(str, paths)) or 'NOT FOUND'}" + (f" (version {chrome_version()})" if chrome_version() else ""))
    lines.append(f"Browser setting: {config.BROWSER_CHANNEL}; sandbox: {'on' if config.CHROME_SANDBOX else 'off'}")
    lines.append(f"Cockpit data folder: {config.STATE_DIR}")
    if "onedrive" in str(config.STATE_DIR).lower():
        lines.append("  WARNING: this folder is inside OneDrive. Set IDR_STATE_DIR to a local folder.")
    from config import BROWSER_PROFILE_DIR
    left = cockpit_browser_pids(BROWSER_PROFILE_DIR)
    lines.append(f"Leftover cockpit Chrome windows: {len(left)}" + (" (the cockpit closes them at start)" if left else ""))
    pol = chrome_policies()
    lines.append("Chrome policies on this PC: " + (", ".join(f"{k}={v}" for k, v in sorted(pol.items())) if pol else "none found in the registry"))
    for b in blocking_policies(pol):
        lines.append("  BLOCKS THE COCKPIT: " + b)
    lines.append("")
    lines.append("Test start of Chrome for the cockpit...")
    try:
        from playwright.sync_api import sync_playwright
        import tempfile
        from bot_engine import CHROME_PRIVACY_ARGS
        with sync_playwright() as pw:
            opts = dict(headless=False, args=CHROME_PRIVACY_ARGS, ignore_default_args=["--enable-automation"],
                        chromium_sandbox=config.CHROME_SANDBOX, timeout=config.LAUNCH_TIMEOUT_MS)
            if config.CHROMIUM_EXECUTABLE:
                opts["executable_path"] = config.CHROMIUM_EXECUTABLE
            elif config.BROWSER_CHANNEL in ("chrome", "msedge"):
                opts["channel"] = config.BROWSER_CHANNEL
            ctx = pw.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="idr-check-"), **opts)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_content("<h1>IDR Cockpit check</h1>")
            ok = page.evaluate("() => document.querySelector('h1').textContent")
            ctx.close()
        lines.append(f"  OK: the cockpit can control Chrome ({ok}).")
    except Exception as exc:
        lines.append("  FAILED: " + explain_launch_failure(exc, Path(".")))
    return "\n".join(lines)


# Leftover cockpit windows ------------------------------------------------------------------------
def _norm_path(p: str) -> str:
    return os.path.normcase(os.path.normpath(p.strip().strip('"')))


def cockpit_browser_pids(profile_dir: Path) -> list[int]:
    """Chrome processes started on the cockpit's own profile folder (never the person's own Chrome)."""
    target = _norm_path(str(profile_dir))
    found: list[int] = []
    if os.name == "nt":
        import csv
        import io
        import subprocess
        # No double quotes in the command, so Windows argument quoting cannot break it.
        ps = ("Get-CimInstance Win32_Process -Filter 'Name=''chrome.exe'' or Name=''msedge.exe''' | "
              "Select-Object ProcessId,CommandLine | ConvertTo-Csv -NoTypeInformation")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                                 timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        rows = csv.DictReader(io.StringIO(out))
        procs = [(int(r["ProcessId"]), r.get("CommandLine") or "") for r in rows if r.get("ProcessId", "").isdigit()]
    else:
        procs = []
        for d in Path("/proc").iterdir() if Path("/proc").exists() else []:
            if d.name.isdigit():
                try:
                    procs.append((int(d.name), (d / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="ignore")))
                except OSError:
                    continue
    for pid, cmd in procs:
        value = user_data_dir_of(cmd)
        if value and _norm_path(value) == target and pid != os.getpid():
            found.append(pid)
    return found


def user_data_dir_of(cmd: str) -> str:
    """The --user-data-dir of a command line, also when Windows quoted it ("--user-data-dir=C:\\A B\\p")."""
    import re as _re
    i = cmd.find("--user-data-dir=")
    if i < 0:
        return ""
    rest = cmd[i + len("--user-data-dir="):]
    if rest.startswith('"'):
        return rest[1:].split('"', 1)[0]
    if i > 0 and cmd[i - 1] == '"':
        return rest.split('"', 1)[0]
    return _re.split(r"\s+--|\s+(?=[a-z]+:)", rest, maxsplit=1)[0].strip()


def close_leftover_windows(profile_dir: Path) -> int:
    """Closes Chrome windows left open on the cockpit profile by an earlier start. Returns how many."""
    pids = cockpit_browser_pids(profile_dir)
    for pid in pids:
        try:
            if os.name == "nt":
                import subprocess
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            else:
                import signal
                os.kill(pid, signal.SIGKILL)
        except (OSError, Exception):
            continue
    if pids:
        import time
        deadline = time.time() + 10
        while time.time() < deadline and cockpit_browser_pids(profile_dir):
            time.sleep(0.3)
        for lock in ("SingletonLock", "SingletonSocket", "SingletonCookie", "lockfile"):
            try:
                (profile_dir / lock).unlink()
            except OSError:
                pass
    return len(pids)


def explain_disconnect(profile_dir: Path) -> str:
    """Chrome started, then the cockpit lost it at once (it handed over to another window, or restarted itself)."""
    if cockpit_browser_pids(profile_dir):
        return ("Chrome handed the cockpit's window to another Chrome window that uses the cockpit profile and could not "
                "be closed. Close all Chrome windows titled with about:blank, then start again.")
    pol = chrome_policies()
    hints = [h for k, h in (("BrowserSignin", "BrowserSignin (Chrome sign-in is forced)"),
                            ("CloudManagementEnrollmentToken", "Chrome is enrolled in cloud management")) if k in pol]
    return ("Chrome opened and then closed the cockpit's connection right away (it restarted itself or another program "
            "closed it). " + ("This PC has: " + "; ".join(hints) + ". " if hints else "") +
            "Double-click 'Check this PC.bat' and send the report to IT.")
