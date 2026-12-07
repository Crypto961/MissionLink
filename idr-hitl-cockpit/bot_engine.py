"""Playwright automation for the Notice of IDR Initiation form.

IDRBot fills one case and stops before Submit. It never submits: `_click` refuses any element that
matches portal_selectors.SUBMIT_BUTTON (or is a submit-type control). BotWorker is a thread that owns
the Playwright objects, so the Streamlit cockpit only ever talks to it through queues.
"""
from __future__ import annotations

import json
import queue
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import config
import portal_selectors as sel
from models import IDRCase


class BotState(str, Enum):
    IDLE = "Idle"
    LAUNCHING = "Launching browser"
    WAITING_FOR_LOGIN = "Waiting for sign-in / MFA"
    FILLING = "Filling form"
    AWAITING_HUMAN_SUBMIT = "Awaiting human review and Submit"
    SUBMITTED_BY_HUMAN = "Submitted by operator"
    CLOSED = "Browser closed"
    ERROR = "Error"


class BotError(RuntimeError):
    pass


class SubmitGuardError(BotError):
    """Raised when code tries to click the final Submit. This is the HITL safety stop."""


class SelectorNotFound(BotError):
    pass


class LoginTimeout(BotError):
    pass


class PortalNotAllowed(BotError):
    pass


# Logging --------------------------------------------------------------------------------------------
LogSink = Callable[[dict[str, Any]], None]


class ActionLog:
    """Every bot action goes to the UI sink and to logs/bot-YYYYMMDD.jsonl. Never document contents."""

    def __init__(self, sink: Optional[LogSink] = None, log_dir: Path = config.LOG_DIR):
        self.sink = sink
        self.case_id: Optional[str] = None
        log_dir.mkdir(parents=True, exist_ok=True)
        self.path = log_dir / f"bot-{datetime.now():%Y%m%d}.jsonl"
        self.entries: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def __call__(self, action: str, detail: str = "", level: str = "INFO") -> None:
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "level": level,
            "case_id": self.case_id,
            "action": action,
            "detail": detail,
        }
        with self._lock:
            self.entries.append(entry)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry) + "\n")
        if self.sink:
            self.sink(entry)


# Results --------------------------------------------------------------------------------------------
@dataclass
class FieldResult:
    key: str
    label: str
    expected: str
    actual: str
    selector: str
    ok: bool


@dataclass
class FillResult:
    case_id: str
    state: BotState
    fields: list[FieldResult] = field(default_factory=list)
    submit_selector: Optional[str] = None
    error: Optional[str] = None

    @property
    def all_verified(self) -> bool:
        return bool(self.fields) and all(f.ok for f in self.fields)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        return d


def check_portal_url(url: str) -> None:
    """Only the configured portal hosts (or a local file, for the mock form) may be opened."""
    parsed = urlparse(url)
    if parsed.scheme == "file":
        return
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in config.ALLOWED_PORTAL_HOSTS):
        raise PortalNotAllowed(f"{url} is not an allowed portal (allowed: {', '.join(config.ALLOWED_PORTAL_HOSTS)})")


# The bot --------------------------------------------------------------------------------------------
class IDRBot:
    """Fills one case at a time in a headed, persistent Chromium. Use from one thread only."""

    _TARGET_ATTR = "data-idr-bot-target"

    def __init__(
        self,
        log: Optional[ActionLog] = None,
        slow_mo: Optional[int] = None,
        headless: Optional[bool] = None,
        profile_dir: Optional[Path] = None,
    ):
        self.log = log or ActionLog()
        self.slow_mo = config.SLOW_MO_MS if slow_mo is None else slow_mo
        self.headless = config.HEADLESS if headless is None else headless
        self.profile_dir = Path(profile_dir or config.BROWSER_PROFILE_DIR)
        self.state = BotState.IDLE
        self._pw = None
        self.context = None
        self.page = None

    # Browser lifecycle ------------------------------------------------------------------------------
    def start(self) -> None:
        if self.is_open:
            return
        from playwright.sync_api import sync_playwright

        self._set_state(BotState.LAUNCHING)
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        options: dict[str, Any] = {
            "user_data_dir": str(self.profile_dir),
            "headless": self.headless,
            "slow_mo": self.slow_mo,
            "viewport": config.VIEWPORT,
            "accept_downloads": False,
        }
        if config.CHROMIUM_EXECUTABLE:
            options["executable_path"] = config.CHROMIUM_EXECUTABLE
        self.context = self._pw.chromium.launch_persistent_context(**options)
        self.context.set_default_timeout(config.ACTION_TIMEOUT_MS)
        self.context.set_default_navigation_timeout(config.NAVIGATION_TIMEOUT_MS)
        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.log("browser_started", f"profile={self.profile_dir} headless={self.headless} slow_mo={self.slow_mo}ms")

    @property
    def is_open(self) -> bool:
        return self.context is not None and self.page is not None and not self.page.is_closed()

    def close(self) -> None:
        if self.context is not None:
            try:
                self.context.close()
            except Exception:  # already closed by the operator
                pass
        if self._pw is not None:
            self._pw.stop()
        self.context = self.page = self._pw = None
        self._set_state(BotState.CLOSED)
        self.log("browser_closed")

    # Steps ------------------------------------------------------------------------------------------
    def open_portal(self, url: str = config.PORTAL_URL) -> None:
        check_portal_url(url)
        self.start()
        if self.page.is_closed():
            self.page = self.context.new_page()
        self.log("navigate", url)
        self.page.goto(url, wait_until="domcontentloaded")

    def wait_for_login(self, timeout_ms: int = config.LOGIN_TIMEOUT_MS) -> str:
        """Wait (up to minutes) for the form, so the operator can sign in and finish MFA by hand."""
        self._set_state(BotState.WAITING_FOR_LOGIN)
        self.log("wait_for_login", f"sign in and complete MFA in the browser window (up to {timeout_ms // 1000}s)")
        locator = self.page.locator(sel.FORM_READY[0])
        for candidate in sel.FORM_READY[1:]:
            locator = locator.or_(self.page.locator(candidate))
        try:
            locator.first.wait_for(state="visible", timeout=timeout_ms)
        except Exception as exc:
            self.log("login_timeout", f"form not shown after {timeout_ms // 1000}s", level="ERROR")
            raise LoginTimeout("The form did not appear. Sign in and open the Notice of IDR Initiation form.") from exc
        check_portal_url(self.page.url)  # a redirect must not land the bot on another site
        self.log("form_ready", self.page.url)
        return self.page.url

    def fill_case(self, case: IDRCase) -> FillResult:
        """Fill every section, attach the document, verify, and stop at the review page."""
        self.log.case_id = case.case_id
        self._set_state(BotState.FILLING)
        result = FillResult(case_id=case.case_id, state=BotState.FILLING)
        values = case.portal_values()
        try:
            for section in sel.SECTION_ORDER:
                _, section_selector = self._resolve(sel.SECTION_READY[section], f"section {section}",
                                                    timeout_ms=config.ACTION_TIMEOUT_MS, state="visible")
                self.log("section", f"{section} ({section_selector})")
                for key, spec in sel.FIELDS.items():
                    if spec.section != section:
                        continue
                    if spec.kind == "file":
                        result.fields.append(self._attach(key, spec, case.supporting_doc_path))
                    else:
                        result.fields.append(self._fill(key, spec, values[key]))
                if section != sel.SECTION_ORDER[-1]:
                    self._click(sel.CONTINUE_BUTTON, f"continue from {section}")
            submit, submit_selector = self._resolve(sel.SUBMIT_BUTTON, "submit button", state="visible")
            submit.evaluate(
                "el => { el.scrollIntoView({block: 'center'});"
                " el.style.outline = '4px solid #d97706'; el.style.outlineOffset = '3px'; }"
            )
            result.submit_selector = submit_selector
            failed = [f.key for f in result.fields if not f.ok]
            if failed:
                self.log("verify_failed", ", ".join(failed), level="WARNING")
            self._set_state(BotState.AWAITING_HUMAN_SUBMIT)
            result.state = BotState.AWAITING_HUMAN_SUBMIT
            self.log("paused_for_human", "Review every field in the browser, then click Submit yourself. "
                                         "The bot will not submit.")
        except BotError as exc:
            result.state, result.error = BotState.ERROR, str(exc)
            self._set_state(BotState.ERROR)
            self.log("fill_failed", str(exc), level="ERROR")
        except Exception as exc:  # Playwright timeouts and the like: report, never retry-click
            result.state, result.error = BotState.ERROR, f"{type(exc).__name__}: {exc}"
            self._set_state(BotState.ERROR)
            self.log("fill_failed", result.error, level="ERROR")
        return result

    def check_operator(self) -> tuple[BotState, Optional[str]]:
        """One non-blocking look at the browser while it waits for the person.

        Returns (state, confirmation number shown by the portal, if any). The cockpit uses the number
        only as a suggestion; the operator still types or confirms it.
        """
        if not self.is_open:
            self._set_state(BotState.CLOSED)
            return self.state, None
        for candidate in sel.CONFIRMATION_NUMBER:
            loc = self.page.locator(candidate).first
            try:
                if loc.count() and loc.is_visible():
                    number = loc.inner_text().strip()
                    if self.state is not BotState.SUBMITTED_BY_HUMAN:
                        self._set_state(BotState.SUBMITTED_BY_HUMAN)
                        self.log("human_submitted", f"portal shows {number}")
                    return self.state, number
            except Exception:
                continue
        return self.state, None

    # Element helpers --------------------------------------------------------------------------------
    def _resolve(self, candidates, what: str, timeout_ms: int = config.SELECTOR_PROBE_MS, state: str = "attached"):
        """First candidate that appears wins. Each one gets `timeout_ms` before the next is tried."""
        for candidate in candidates:
            loc = self.page.locator(candidate).first
            try:
                loc.wait_for(state=state, timeout=timeout_ms)
                return loc, candidate
            except Exception:
                self.log("selector_miss", f"{what}: {candidate}", level="DEBUG")
        self.log("selector_not_found", f"{what}: tried {list(candidates)}", level="ERROR")
        raise SelectorNotFound(f"Could not find {what}. Update portal_selectors.py (tried {list(candidates)})")

    def _is_submit(self, loc) -> bool:
        """True if the element is (or is inside) the final Submit, by any SUBMIT_BUTTON selector or type."""
        loc.evaluate(f"el => el.setAttribute('{self._TARGET_ATTR}', '1')")
        try:
            if loc.evaluate("el => { const b = el.closest('button, input, [role=button]'); if (!b) return false;"
                            " const label = (b.innerText || b.value || b.getAttribute('aria-label') || '').trim();"
                            " return (b.type || '').toLowerCase() === 'submit' || /^submit\\b/i.test(label); }"):
                return True
            for candidate in sel.SUBMIT_BUTTON:
                hit = self.page.locator(candidate).evaluate_all(
                    f"els => els.some(e => e.hasAttribute('{self._TARGET_ATTR}') "
                    f"|| !!e.querySelector('[{self._TARGET_ATTR}]'))"
                )
                if hit:
                    return True
            return False
        finally:
            loc.evaluate(f"el => el.removeAttribute('{self._TARGET_ATTR}')")

    def _click(self, candidates, what: str) -> None:
        loc, candidate = self._resolve(candidates, what, state="visible")
        if self._is_submit(loc):
            self.log("submit_blocked", f"refused to click {what} ({candidate}): final Submit is for the operator",
                     level="ERROR")
            raise SubmitGuardError(f"Refused to click {what}: it is the final Submit button")
        self.log("click", f"{what} ({candidate})")
        loc.click()

    def _fill(self, key: str, spec: sel.FieldSpec, value: str) -> FieldResult:
        loc, candidate = self._resolve(spec.selectors, spec.label, timeout_ms=config.SELECTOR_PROBE_MS, state="visible")
        if spec.kind == "select":
            loc.select_option(label=value)
            actual = loc.evaluate("el => el.selectedIndex >= 0 ? el.options[el.selectedIndex].text.trim() : ''")
        else:
            loc.fill(value)
            actual = loc.input_value()
        ok = actual == value
        self.log("fill", f"{key} = {value!r} via {candidate}" + ("" if ok else f" (read back {actual!r})"),
                 level="INFO" if ok else "WARNING")
        return FieldResult(key, spec.label, value, actual, candidate, ok)

    def _attach(self, key: str, spec: sel.FieldSpec, path: Path) -> FieldResult:
        loc, candidate = self._resolve(spec.selectors, spec.label)
        loc.set_input_files(str(path))
        names = loc.evaluate("el => Array.from(el.files || []).map(f => f.name)")
        ok = path.name in names
        size_kb = path.stat().st_size / 1024
        self.log("attach", f"{key} = {path.name} ({size_kb:.1f} KB) via {candidate}",
                 level="INFO" if ok else "WARNING")
        return FieldResult(key, spec.label, path.name, ", ".join(names), candidate, ok)

    def _set_state(self, state: BotState) -> None:
        if state is not self.state:
            self.state = state
            self.log("state", state.value)


# Worker thread --------------------------------------------------------------------------------------
class BotWorker(threading.Thread):
    """Owns IDRBot on its own thread. The cockpit sends commands and drains log entries."""

    def __init__(self, slow_mo: Optional[int] = None, headless: Optional[bool] = None,
                 profile_dir: Optional[Path] = None):
        super().__init__(name="idr-bot", daemon=True)
        self.commands: "queue.Queue[tuple]" = queue.Queue()
        self.logs: "queue.Queue[dict[str, Any]]" = queue.Queue()
        self._bot_kwargs = {"slow_mo": slow_mo, "headless": headless, "profile_dir": profile_dir}
        self.bot: Optional[IDRBot] = None
        self.state = BotState.IDLE
        self.current_case_id: Optional[str] = None
        self.last_result: Optional[FillResult] = None
        self.detected_confirmation: Optional[str] = None
        self.busy = threading.Event()

    # Called from the cockpit ------------------------------------------------------------------------
    def fill(self, case: IDRCase, url: str = config.PORTAL_URL) -> None:
        check_portal_url(url)
        self.busy.set()
        self.commands.put(("fill", case, url))

    def close_browser(self) -> None:
        self.commands.put(("close",))

    def shutdown(self) -> None:
        self.commands.put(("stop",))

    def drain_logs(self) -> list[dict[str, Any]]:
        out = []
        while True:
            try:
                out.append(self.logs.get_nowait())
            except queue.Empty:
                return out

    # Thread body ------------------------------------------------------------------------------------
    def run(self) -> None:
        log = ActionLog(sink=self.logs.put)
        while True:
            try:
                command = self.commands.get(timeout=config.OPERATOR_POLL_MS / 1000)
            except queue.Empty:
                self._watch_operator()
                continue
            kind = command[0]
            try:
                if kind == "fill":
                    self._do_fill(log, command[1], command[2])
                elif kind == "close" and self.bot:
                    self.bot.close()
                    self.state = BotState.CLOSED
                elif kind == "stop":
                    if self.bot:
                        self.bot.close()
                    self.state = BotState.CLOSED
                    return
            except Exception as exc:
                self.state = BotState.ERROR
                log("worker_error", f"{type(exc).__name__}: {exc}", level="ERROR")
            finally:
                self.busy.clear()

    def _do_fill(self, log: ActionLog, case: IDRCase, url: str) -> None:
        self.current_case_id = case.case_id
        self.detected_confirmation = None
        self.last_result = None
        log.case_id = case.case_id
        if self.bot is None or not self.bot.is_open:
            self.bot = IDRBot(log=log, **self._bot_kwargs)
        self.state = BotState.LAUNCHING
        self.bot.open_portal(url)
        self.state = BotState.WAITING_FOR_LOGIN
        self.bot.wait_for_login()
        self.state = BotState.FILLING
        self.last_result = self.bot.fill_case(case)
        self.state = self.last_result.state

    def _watch_operator(self) -> None:
        if self.bot is None or self.state not in (BotState.AWAITING_HUMAN_SUBMIT, BotState.SUBMITTED_BY_HUMAN):
            return
        try:
            self.state, number = self.bot.check_operator()
            if number:
                self.detected_confirmation = number
        except Exception:
            self.state = BotState.CLOSED
