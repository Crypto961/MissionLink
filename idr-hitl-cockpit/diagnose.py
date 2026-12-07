"""Why the browser did not start for the cockpit, in plain words. Also `python cockpit.py --check`.

Reads only local things: the browsers' install folders, their policy keys in the Windows registry,
and the cockpit profile folder. Nothing is sent anywhere.
"""
from __future__ import annotations

import os
import platform
import sys
from pathlib import Path
from typing import Optional

import config

BROWSERS = {
    "chrome": {"name": "Google Chrome", "policy_key": r"SOFTWARE\Policies\Google\Chrome",
               "exe": (r"Google\Chrome\Application\chrome.exe",), "version_key": r"Software\Google\Chrome\BLBeacon",
               "linux": ("/usr/bin/google-chrome", "/opt/google/chrome/chrome")},
    "msedge": {"name": "Microsoft Edge", "policy_key": r"SOFTWARE\Policies\Microsoft\Edge",
               "exe": (r"Microsoft\Edge\Application\msedge.exe",), "version_key": r"Software\Microsoft\Edge\BLBeacon",
               "linux": ("/usr/bin/microsoft-edge", "/opt/microsoft/msedge/msedge")},
}
POLICY_KEYS = (BROWSERS["chrome"]["policy_key"],)
# Policies that stop a program from controlling the browser, and what each value means.
BLOCKING = {
    "RemoteDebuggingAllowed": (0, "your organization's browser policy RemoteDebuggingAllowed = 0 (programs may not control the browser)"),
    "DeveloperToolsAvailability": (2, "your organization's browser policy DeveloperToolsAvailability = 2 (developer tools blocked)"),
}


def browser_name(channel: str) -> str:
    return BROWSERS.get(channel, {}).get("name", "the browser")


def browser_paths(channel: str) -> list[Path]:
    info = BROWSERS.get(channel)
    if not info:
        return []
    if os.name != "nt":
        return [Path(p) for p in info["linux"] if Path(p).exists()]
    roots = [os.environ.get(k) for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    return [Path(r) / e for r in roots if r for e in info["exe"] if (Path(r) / e).exists()]


def browser_version(channel: str) -> str:
    if os.name != "nt" or channel not in BROWSERS:
        return ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, BROWSERS[channel]["version_key"]) as k:
            return str(winreg.QueryValueEx(k, "version")[0])
    except OSError:
        return ""


def browser_policies(channel: str) -> dict[str, object]:
    """Policies IT set for that browser on this PC (registry). Cloud-managed policies may not show here."""
    out: dict[str, object] = {}
    if os.name != "nt" or channel not in BROWSERS:
        return out
    import winreg
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, BROWSERS[channel]["policy_key"]) as key:
                i = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, i)
                    except OSError:
                        break
                    out[name] = value
                    i += 1
        except OSError:
            continue
    return out


def chrome_paths() -> list[Path]:
    return browser_paths("chrome")


def chrome_version() -> str:
    return browser_version("chrome")


def chrome_policies() -> dict[str, object]:
    return browser_policies("chrome")


def blocking_policies(policies: Optional[dict] = None) -> list[str]:
    policies = chrome_policies() if policies is None else policies
    out = []
    for name, (bad, text) in BLOCKING.items():
        try:
            if name in policies and int(policies[name]) == bad:
                out.append(text)
        except (TypeError, ValueError):
            continue
    return out


def _policies_for(channel: str) -> dict:
    return chrome_policies() if channel == "chrome" else browser_policies(channel)


def _paths_for(channel: str) -> list[Path]:
    return chrome_paths() if channel == "chrome" else browser_paths(channel)


def explain_launch_failure(exc: Exception, profile_dir: Path, channel: Optional[str] = None) -> str:
    raw = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
    channel = channel or config.BROWSER_CHANNEL
    name = browser_name(channel)
    other = "msedge" if channel == "chrome" else "chrome"
    tip = (" To try Microsoft Edge instead, double-click 'Start IDR Cockpit with Edge.bat' (ask IT first whether Edge is "
           "approved for this work)." if channel == "chrome" else "")
    if channel in BROWSERS and not config.CHROMIUM_EXECUTABLE and os.name == "nt" and not _paths_for(channel):
        return f"{name} is not installed on this PC." + (f" Install it, or use {browser_name(other)}." if _paths_for(other) else " Install it, then start again.")
    blocked = blocking_policies(_policies_for(channel)) if channel in BROWSERS else []
    if blocked:
        return (f"{name} opened, but it does not let the cockpit control it: " + "; ".join(blocked) + ". "
                f"This is a security setting from your IT admin, so the cockpit cannot work in {name} on this PC "
                "until IT allows it (or says which browser to use). Double-click 'Check this PC.bat' and send IT the report." + tip)
    if "Timeout" in raw or "timed out" in raw.lower():
        return (f"{name} opened but did not accept the cockpit's connection within {config.LAUNCH_TIMEOUT_MS // 1000} seconds "
                "(it stays on a blank page). The usual cause on work PCs is a policy from IT that blocks programs from "
                f"controlling {name}; it can be set from an admin console, so it may not show on this PC. "
                "Double-click 'Check this PC.bat' and send the report to IT." + tip)
    if ("user data directory is already in use" in raw.lower() or "existing browser session" in raw.lower()
            or "has been closed" in raw.lower()):
        return explain_disconnect(profile_dir)
    return f"Could not open {name}: {raw}"


def try_browser(channel: str) -> str:
    """Starts the browser once with the cockpit's settings on a throwaway profile. Returns 'OK' or the reason."""
    try:
        import tempfile
        from playwright.sync_api import sync_playwright
        from bot_engine import CHROME_PRIVACY_ARGS
        with sync_playwright() as pw:
            opts = dict(headless=False, args=CHROME_PRIVACY_ARGS, ignore_default_args=["--enable-automation"],
                        chromium_sandbox=config.CHROME_SANDBOX, timeout=config.LAUNCH_TIMEOUT_MS)
            if config.CHROMIUM_EXECUTABLE:
                opts["executable_path"] = config.CHROMIUM_EXECUTABLE
            else:
                opts["channel"] = channel
            ctx = pw.chromium.launch_persistent_context(tempfile.mkdtemp(prefix="idr-check-"), **opts)
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.set_content("<h1>IDR Cockpit check</h1>")
            page.evaluate("() => document.querySelector('h1').textContent")
            ctx.close()
        return "OK"
    except Exception as exc:
        return explain_launch_failure(exc, Path("."), channel)


def report() -> str:
    lines = ["IDR Cockpit check (local only; nothing is sent anywhere)", ""]
    lines.append(f"Windows/OS: {platform.platform()}")
    lines.append(f"Python: {sys.version.split()[0]}")
    try:
        from importlib.metadata import version
        lines.append(f"Playwright: {version('playwright')}")
    except Exception:
        lines.append("Playwright: not installed")
    lines.append(f"Browser the cockpit uses: {browser_name(config.BROWSER_CHANNEL)}; sandbox: {'on' if config.CHROME_SANDBOX else 'off'}")
    lines.append(f"Cockpit data folder: {config.STATE_DIR}")
    if "onedrive" in str(config.STATE_DIR).lower():
        lines.append("  WARNING: this folder is inside OneDrive. Set IDR_STATE_DIR to a local folder.")
    left = cockpit_browser_pids(config.BROWSER_PROFILE_DIR)
    lines.append(f"Leftover cockpit browser windows: {len(left)}" + (" (the cockpit closes them at start)" if left else ""))
    results = {}
    for channel in ("chrome", "msedge"):
        name = browser_name(channel)
        paths = _paths_for(channel)
        lines.append("")
        lines.append(f"{name}: {', '.join(map(str, paths)) or 'not installed'}" +
                     (f" (version {browser_version(channel)})" if browser_version(channel) else ""))
        if not paths and not config.CHROMIUM_EXECUTABLE:
            continue
        pol = _policies_for(channel)
        lines.append(f"  Policies set by IT: " + (", ".join(f"{k}={v}" for k, v in sorted(pol.items())) if pol else "none found in the registry"))
        for b in blocking_policies(pol):
            lines.append("  BLOCKS THE COCKPIT: " + b)
        results[channel] = try_browser(channel)
        lines.append("  Test start: " + ("OK, the cockpit can work in " + name if results[channel] == "OK" else "FAILED: " + results[channel]))
    lines.append("")
    ok = [browser_name(c) for c, r in results.items() if r == "OK"]
    lines.append("Result: " + (("the cockpit can work in " + " and ".join(ok) + ".") if ok else
                               "the cockpit cannot control any browser on this PC. Send this report to IT."))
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
