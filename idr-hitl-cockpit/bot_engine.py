"""Co-pilot for the Notice of IDR Initiation web form.

The person drives the portal: they sign in, click Start a Dispute, and enter the Prep Studio
reference number in the cockpit panel shown on the portal page. From then on the bot watches the
screen. Each time a portal page appears it recognizes the page by its heading and fills that page's
empty fields from the Prep Studio fill plan. The person clicks Next, Save & Add Another, answers
pop-ups and clicks Submit. The bot never clicks a button or a link (see _assert_safe).

IDRBot is used from one thread. BotWorker is that thread for the cockpit: it owns Playwright and
the cockpit talks to it through a command queue.
"""
from __future__ import annotations

import concurrent.futures
import json
import queue
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import config
import portal_selectors as sel
from models import CONFIRMATION_PATTERN, FillPlan, PlanField, PlanLine, PlanPage, plan_problems
from prep_studio import PrepStudio, StudioError, delete_files

US_STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado", "CT": "Connecticut",
    "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana",
    "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "PR": "Puerto Rico", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}


class BotState(str, Enum):
    IDLE = "Idle"
    LAUNCHING = "Opening browser"
    CONNECTING = "Connecting to Prep Studio"
    WAITING_FOR_REFERENCE = "Waiting for a reference number"
    LOADING = "Loading dispute"
    WATCHING = "Watching the portal"
    FILLING = "Filling this page"
    REVIEW = "On Review & Submit: the person checks and submits"
    SUBMITTED_BY_HUMAN = "Submitted by the person"
    CLOSED = "Browser closed"
    ERROR = "Error"


class BotError(RuntimeError):
    pass


class UnsafeClick(BotError):
    """Raised when code tries to click something that is not a form input. This is the HITL safety stop."""


class FieldNotFound(BotError):
    pass


class PortalNotAllowed(BotError):
    pass


# Logging --------------------------------------------------------------------------------------------
class ActionLog:
    """Every bot action goes to the UI sink and to logs/bot-YYYYMMDD.jsonl. Never document contents."""

    def __init__(self, sink: Optional[Callable[[dict], None]] = None, log_dir: Path = config.LOG_DIR):
        self.sink = sink
        self.dispute_id: Optional[str] = None
        log_dir.mkdir(parents=True, exist_ok=True)
        self.path = log_dir / f"bot-{datetime.now():%Y%m%d}.jsonl"
        self.entries: list[dict[str, Any]] = []
        self._lock = threading.Lock()

    def __call__(self, action: str, detail: str = "", level: str = "INFO") -> None:
        entry = {"ts": datetime.now().isoformat(timespec="seconds"), "level": level, "dispute": self.dispute_id,
                 "action": action, "detail": detail}
        with self._lock:
            self.entries.append(entry)
            del self.entries[:-2000]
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
    status: str  # filled | already | differs | blank | skipped | not_found | error
    note: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("filled", "already", "blank", "skipped")


@dataclass
class PageReport:
    page_id: str
    title: str
    line_no: Optional[int] = None
    fields: list[FieldResult] = field(default_factory=list)
    at: str = field(default_factory=lambda: datetime.now().strftime("%H:%M:%S"))

    def count(self, *statuses: str) -> int:
        return sum(1 for f in self.fields if f.status in statuses)

    def to_dict(self) -> dict:
        return asdict(self)


def check_portal_url(url: str) -> None:
    """Only the configured portal hosts (or a local file, for the demo) may be opened."""
    parsed = urlparse(url)
    if parsed.scheme == "file":
        return
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not any(host == h or host.endswith("." + h) for h in config.ALLOWED_PORTAL_HOSTS):
        raise PortalNotAllowed(f"{url} is not an allowed portal (allowed: {', '.join(config.ALLOWED_PORTAL_HOSTS)})")


def is_portal_url(url: str) -> bool:
    parsed = urlparse(url or "")
    if parsed.scheme == "file":
        return parsed.path.endswith("mock_idr_portal.html")
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and any(host == h or host.endswith("." + h) for h in config.ALLOWED_PORTAL_HOSTS)


def _norm(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip().casefold()


def _norm_money(v: str) -> str:
    s = re.sub(r"[$,\s]", "", v or "")
    try:
        return f"{float(s):.2f}"
    except ValueError:
        return s


def _label_rx(text: str, prefix: bool = False) -> re.Pattern:
    # "/" must be escaped too: Playwright serializes the pattern as a /.../ literal.
    core = re.escape(text.strip().rstrip(":").strip()).replace(r"\ ", r"\s+").replace("/", r"\/")
    return re.compile(r"^\W*" + core + (r"\b" if prefix else r"\W*$"), re.I)


# Overlay: the cockpit panel shown on the portal page ------------------------------------------------
_OVERLAY_JS = r"""
(() => {
  if (window.top !== window) return;
  const hosts = %HOSTS%;
  const ok = location.protocol === 'file:' ? /mock_idr_portal\.html$/.test(location.pathname)
    : location.protocol === 'https:' && hosts.some(h => location.hostname === h || location.hostname.endsWith('.' + h));
  if (!ok) return;
  let root, ui = {}, last = '';
  function send(action, value) { if (window.idrCockpit) window.idrCockpit({ action, value: value || '' }); }
  function build() {
    if (root || !document.body) return;
    const host = document.createElement('div');
    host.setAttribute('data-idr-cockpit', '');
    Object.assign(host.style, { position: 'fixed', right: '16px', bottom: '16px', zIndex: 2147483647 });
    root = host.attachShadow({ mode: 'closed' });
    const css = new CSSStyleSheet();
    css.replaceSync(`
      .p{font:13px/1.4 Inter,'Segoe UI',Arial,sans-serif;width:320px;background:#fff;color:#003B5C;border:1px solid #DCE3EA;border-radius:12px;box-shadow:0 8px 24px rgba(0,59,92,.25);overflow:hidden}
      .h{background:#003B5C;color:#fff;padding:8px 12px;font-weight:700;display:flex;align-items:center;gap:8px}
      .h span{margin-left:auto;font-weight:400;font-size:11px;color:#C8D6E0;cursor:pointer}
      .b{padding:10px 12px}.row{display:flex;gap:6px}.row input{flex:1;padding:6px;border:1px solid #DCE3EA;border-radius:6px;font:inherit}
      .btn{background:#00A3E0;color:#fff;border:0;border-radius:6px;padding:6px 10px;font-weight:600;cursor:pointer}
      .btn.s{background:#E3F5FC;color:#003B5C}.msg{margin:6px 0 0}.dot{width:8px;height:8px;border-radius:50%;background:#94A3B8;display:inline-block}
      .ok{background:#10B981}.warn{background:#F59E0B}.err{background:#E31B23}.kv{color:#475569;font-size:12px}
      .tools{display:flex;gap:6px;margin-top:8px;flex-wrap:wrap}.hint{background:#FEF3DC;color:#6B4A00;border-radius:6px;padding:6px 8px;margin-top:8px}
      .list{margin:6px 0 0;padding-left:16px;color:#E31B23;font-size:12px}.hide{display:none}`);
    root.adoptedStyleSheets = [css];
    const p = document.createElement('div');
    p.className = 'p';
    p.innerHTML = `<div class="h"><i class="dot" id="dot"></i>IDR Cockpit<span id="min">minimize</span></div>
      <div class="b" id="body"><div id="ask"><div class="kv">Prep Studio reference number</div>
      <div class="row"><input id="ref" placeholder="IDR-..." autocomplete="off"><button class="btn" id="go">Start</button></div></div>
      <div id="info" class="hide"><b id="disp"></b><div class="kv" id="sub"></div></div>
      <div class="msg" id="msg"></div><ul class="list" id="probs"></ul><div class="hint hide" id="hint"></div>
      <div class="tools hide" id="tools"><button class="btn s" id="refill">Fill this page again</button>
      <button class="btn s" id="prev">◀ Line</button><button class="btn s" id="next">Line ▶</button><button class="btn s" id="stop">Change dispute</button></div></div>`;
    root.appendChild(p);
    ['dot','min','body','ask','ref','go','info','disp','sub','msg','probs','hint','tools','refill','prev','next','stop'].forEach(id => ui[id] = p.querySelector('#' + id));
    ui.go.addEventListener('click', () => send('reference', ui.ref.value));
    ui.ref.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); send('reference', ui.ref.value); } });
    ui.refill.addEventListener('click', () => send('refill'));
    ui.prev.addEventListener('click', () => send('line', '-1'));
    ui.next.addEventListener('click', () => send('line', '+1'));
    ui.stop.addEventListener('click', () => send('clear'));
    ui.min.addEventListener('click', () => { ui.body.classList.toggle('hide'); ui.min.textContent = ui.body.classList.contains('hide') ? 'open' : 'minimize'; });
    document.documentElement.appendChild(host);
  }
  window.__idrCockpitUpdate = (s) => {
    build();
    const key = JSON.stringify(s);
    if (!ui.msg || key === last) return;
    last = key;
    ui.dot.className = 'dot ' + (s.tone || '');
    ui.ask.classList.toggle('hide', !!s.dispute);
    ui.info.classList.toggle('hide', !s.dispute);
    ui.tools.classList.toggle('hide', !s.dispute);
    ui.prev.classList.toggle('hide', !s.lines); ui.next.classList.toggle('hide', !s.lines);
    ui.disp.textContent = s.dispute || '';
    ui.sub.textContent = s.sub || '';
    ui.msg.textContent = s.message || '';
    ui.probs.innerHTML = '';
    (s.problems || []).slice(0, 6).forEach(t => { const li = document.createElement('li'); li.textContent = t; ui.probs.appendChild(li); });
    ui.hint.classList.toggle('hide', !s.hint); ui.hint.textContent = s.hint || '';
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', build); else build();
})();
"""


# Privacy: what the bot's browser must not send to anyone ------------------------------------------
# Chrome features that send typed text or page content to Google, turned off in the cockpit profile.
CHROME_PRIVACY_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--disable-sync",                # no Chrome Sync of history, autofill or passwords
    "--disable-breakpad",            # no crash reports (they can hold page memory)
    "--no-pings",
    "--disk-cache-size=1",           # keep no copies of portal pages on disk
    "--no-first-run", "--no-default-browser-check",
    "--disable-features=Translate,AutofillServerCommunication,OptimizationHints,MediaRouter,OptimizationGuideModelDownloading",
]
CHROME_PRIVACY_PREFS = {
    "spellcheck": {"use_spelling_service": False},          # Enhanced spell check sends typed text to Google
    "translate": {"enabled": False},
    "search": {"suggest_enabled": False},
    "alternate_error_pages": {"enabled": False},
    "url_keyed_anonymized_data_collection": {"enabled": False},
    "safebrowsing": {"enhanced": False, "scout_reporting_enabled": False},
    "autofill": {"enabled": False, "profile_enabled": False, "credit_card_enabled": False},  # no saved form entries
    "credentials_enable_service": False, "credentials_enable_autosignin": False,
    "profile": {"password_manager_enabled": False},
    "signin": {"allowed_on_next_startup": True},
    "browser": {"has_seen_welcome_page": True},
}


def _merge(base: dict, extra: dict) -> dict:
    for k, v in extra.items():
        base[k] = _merge(base.get(k) if isinstance(base.get(k), dict) else {}, v) if isinstance(v, dict) else v
    return base


def harden_profile(profile_dir: Path) -> None:
    """Writes the privacy settings into the cockpit profile before Chrome starts (Chrome reads them at launch)."""
    prefs = profile_dir / "Default" / "Preferences"
    prefs.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(prefs.read_text(encoding="utf-8")) if prefs.exists() else {}
    except (OSError, ValueError):
        data = {}
    prefs.write_text(json.dumps(_merge(data, CHROME_PRIVACY_PREFS)), encoding="utf-8")


def purge_local_files(files_dir: Path = config.FILES_DIR, log_dir: Path = config.LOG_DIR) -> None:
    """Deletes downloaded dispute documents (copies of Prep Studio files) and logs past their retention."""
    import shutil
    shutil.rmtree(files_dir, ignore_errors=True)
    cutoff = time.time() - config.LOG_RETENTION_DAYS * 86400
    for f in log_dir.glob("bot-*.jsonl") if log_dir.exists() else []:
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
        except OSError:
            pass


# The bot --------------------------------------------------------------------------------------------
class IDRBot:
    """The co-pilot. Call tick() repeatedly; it never blocks for long and never clicks navigation."""

    def __init__(self, log: Optional[ActionLog] = None, slow_mo: Optional[int] = None, headless: Optional[bool] = None,
                 profile_dir: Optional[Path] = None, studio_url: Optional[str] = None, files_dir: Path = config.FILES_DIR):
        self.log = log or ActionLog()
        self.slow_mo = config.SLOW_MO_MS if slow_mo is None else slow_mo
        self.headless = config.HEADLESS if headless is None else headless
        self.profile_dir = Path(profile_dir or config.BROWSER_PROFILE_DIR)
        self.studio_url = studio_url if studio_url is not None else config.PREP_STUDIO_URL
        self.files_dir = files_dir
        self.state = BotState.IDLE
        self._pw = None
        self.context = None
        self.studio: Optional[PrepStudio] = None
        self.studio_page = None
        self._events: list[dict] = []  # from the overlay (binding callbacks only queue; tick handles them)
        self.message = ""
        self.error = ""
        self._reset_dispute()

    def _reset_dispute(self) -> None:
        self.plan: Optional[FillPlan] = None
        self.files: dict[str, Path] = {}
        self.problems: list[str] = []
        self.page_id: Optional[str] = None
        self.page_title = ""
        self.visit = 0
        self.filled_visit: dict[str, int] = {}
        self.line_index = 0
        self.filled_line: Optional[int] = None
        self.reports: list[PageReport] = []
        self.confirmation: Optional[str] = None
        self.started_at: Optional[float] = None
        self.message = ""

    # Browser lifecycle ------------------------------------------------------------------------------
    def start(self) -> None:
        if self.context is not None:
            return
        from playwright.sync_api import sync_playwright

        self.state = BotState.LAUNCHING
        self.profile_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        harden_profile(self.profile_dir)
        options: dict[str, Any] = {
            "user_data_dir": str(self.profile_dir), "headless": self.headless, "slow_mo": self.slow_mo,
            "viewport": config.VIEWPORT, "accept_downloads": False,
            # Google sign-in refuses browsers that announce automation.
            "ignore_default_args": ["--enable-automation"],
            "args": CHROME_PRIVACY_ARGS,
        }
        if config.CHROMIUM_EXECUTABLE:
            options["executable_path"] = config.CHROMIUM_EXECUTABLE
            channel = "chromium (IDR_CHROMIUM_EXECUTABLE)"
        elif config.BROWSER_CHANNEL in ("chrome", "msedge"):
            options["channel"] = channel = config.BROWSER_CHANNEL
        else:
            channel = "chromium"
        try:
            self.context = self._pw.chromium.launch_persistent_context(**options)
        except Exception as exc:
            name = {"chrome": "Google Chrome", "msedge": "Microsoft Edge"}.get(config.BROWSER_CHANNEL, "the browser")
            raise BotError(f"Could not open {name}. Install it (or close a cockpit window that is already open), "
                           f"then try again. ({str(exc).splitlines()[0]})") from exc
        self.log("browser_started", f"{channel}, cockpit profile, slow_mo={self.slow_mo}ms")
        self.context.set_default_timeout(config.ACTION_TIMEOUT_MS)
        self.context.set_default_navigation_timeout(config.NAVIGATION_TIMEOUT_MS)
        self.context.add_init_script(_OVERLAY_JS.replace("%HOSTS%", json.dumps(list(config.ALLOWED_PORTAL_HOSTS))))
        self.context.expose_binding("idrCockpit", self._on_overlay)
        self.state = BotState.WAITING_FOR_REFERENCE

    @property
    def is_open(self) -> bool:
        try:
            return self.context is not None and len(self.context.pages) > 0
        except Exception:
            return False

    def close(self) -> None:
        if self.plan:
            delete_files(self.plan.id, self.files_dir)
        if self.context is not None:
            try:
                self.context.close()
            except Exception:
                pass
        if self._pw is not None:
            self._pw.stop()
        self.context = self._pw = self.studio = self.studio_page = None
        self.state = BotState.CLOSED
        self.log("browser_closed")

    # Prep Studio ------------------------------------------------------------------------------------
    def connect_studio(self, url: Optional[str] = None, timeout_ms: int = config.LOGIN_TIMEOUT_MS):
        url = url or self.studio_url
        if not url:
            raise StudioError("Set the Prep Studio web app URL in the cockpit (Settings) first.")
        self.start()
        self.state = BotState.CONNECTING
        if self.studio_page is None or self.studio_page.is_closed():
            self.studio_page = self.context.new_page()
        self.studio = PrepStudio(self.studio_page, url, self.log)
        hello = self.studio.connect(timeout_ms)
        self.studio_url = url
        self.state = BotState.WAITING_FOR_REFERENCE if not self.plan else BotState.WATCHING
        return hello

    def studio_queue(self):
        if self.studio is None:
            raise StudioError("Connect Prep Studio first.")
        return self.studio.queue()

    def studio_hello(self):
        return self.studio.hello if self.studio else None

    def open_portal(self, url: str = config.PORTAL_URL):
        """Opens (or re-uses) the portal tab. The person then signs in and clicks Start a Dispute."""
        check_portal_url(url)
        self.start()
        page = self.portal_page() or self._blank_page()
        page.bring_to_front()
        self.log("navigate", url)
        page.goto(url, wait_until="domcontentloaded")
        return page

    def _blank_page(self):
        for p in self.context.pages:
            if p is not self.studio_page and p.url in ("about:blank", ""):
                return p
        return self.context.new_page()

    def portal_page(self):
        """The portal tab: the most recently opened tab that shows an allowed portal page."""
        if self.context is None:
            return None
        pages = [p for p in self.context.pages if not p.is_closed() and p is not self.studio_page and is_portal_url(p.url)]
        return pages[-1] if pages else None

    # Assigning a dispute ----------------------------------------------------------------------------
    def load_reference(self, reference: str) -> FillPlan:
        """Fetch the fill plan and documents from Prep Studio for a reference number (dispute id)."""
        ref = reference.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9-]{2,40}", ref):
            raise BotError("Enter the Prep Studio reference number, like IDR-261207-AB12.")
        if self.studio is None:
            self.connect_studio()
        self.state = BotState.LOADING
        self.log.dispute_id = ref
        self.log("load", ref)
        plan = self.studio.plan(ref)
        files = self.studio.download(plan, self.files_dir)
        self.assign(plan, files)
        return plan

    def assign(self, plan: FillPlan, files: dict[str, Path]) -> list[str]:
        if self.plan and self.plan.id != plan.id:
            delete_files(self.plan.id, self.files_dir)  # only one dispute's documents on disk at a time
        self._reset_dispute()
        self.plan, self.files = plan, files
        self.log.dispute_id = plan.id
        self.problems = plan_problems(plan, files)
        self.started_at = time.time()
        if self.problems:
            self.log("plan_problems", f"{len(self.problems)} problem(s); shown in the cockpit, not logged", level="WARNING")
            self.message = "Fix these in Prep Studio first. The bot fills nothing until they are fixed."
        else:
            self.message = "Ready. Go to the first page of the form; the bot fills each page you open."
        self.state = BotState.WATCHING
        self.log("assigned", f"{plan.id} · {plan.kind} · {len(plan.lines)} line(s) · {len(plan.documents())} document(s)")
        return self.problems

    def clear(self) -> None:
        if self.plan:
            delete_files(self.plan.id, self.files_dir)
            self.log("cleared", self.plan.id)
        self._reset_dispute()
        self.log.dispute_id = None
        self.state = BotState.WAITING_FOR_REFERENCE

    # Overlay events ---------------------------------------------------------------------------------
    def _on_overlay(self, source, payload) -> None:
        # Runs inside Playwright's event dispatch: only queue, never call Playwright here.
        if isinstance(payload, dict):
            self._events.append(payload)

    def _handle_events(self) -> None:
        while self._events:
            ev = self._events.pop(0)
            action, value = ev.get("action"), str(ev.get("value") or "")
            self.log("panel", action + (f" {value.strip().upper()[:40]}" if action == "reference" else ""))
            try:
                if action == "reference":
                    self.load_reference(value)
                    self.visit += 1  # fill the page that is on screen now
                elif action == "refill":
                    self.refill()
                elif action == "line" and self.plan:
                    self.set_line(self.line_index + (1 if value == "+1" else -1))
                elif action == "clear":
                    self.clear()
            except Exception as exc:
                self.error = str(exc)
                self.message = str(exc)
                self.log("panel_error", type(exc).__name__, level="ERROR")
                if self.plan is None:
                    self.state = BotState.WAITING_FOR_REFERENCE

    def refill(self) -> None:
        """Fill the page on screen again, replacing what is there."""
        self._force = True
        self.visit += 1

    def set_line(self, index: int) -> None:
        if not self.plan:
            return
        self.line_index = max(0, min(len(self.plan.lines) - 1, index))
        self.filled_line = None
        self._force = True
        self.log("line_selected", f"line {self.plan.lines[self.line_index].line_no}")

    # The watch loop step ----------------------------------------------------------------------------
    _force = False

    def tick(self) -> dict:
        """Look at the portal once, fill the page on screen if needed, and update the panel."""
        if self.context is None:
            return self.status()
        self._handle_events()
        page = self.portal_page()
        if page is None:
            self._set_page(None, "")
            return self.status()
        try:
            page_id, title = self.detect(page)
            self._set_page(page_id, title)
            if self.plan and not self.problems and page_id:
                self._act(page, page_id)
        except Exception as exc:
            if "closed" in str(exc).lower():
                return self.status()
            self.error = f"{type(exc).__name__}: {exc}".split("\n")[0]
            self.log("tick_error", type(exc).__name__, level="ERROR")
        self._update_overlay(page)
        return self.status()

    def _set_page(self, page_id: Optional[str], title: str) -> None:
        if page_id != self.page_id:
            self.visit += 1
            self.page_id, self.page_title = page_id, title
            if page_id:
                self.log("page", f"{title} ({page_id})")

    def detect(self, page) -> tuple[Optional[str], str]:
        """Which page is on screen: a plan page id, 'confirmation', 'start', or None."""
        candidates: list[tuple[str, str]] = [("confirmation", t) for t in sel.CONFIRMATION_HEADING]
        if self.plan:
            p = self.plan
            refs = [(p.review_page.id, p.review_page.title), (p.final_page.id, p.final_page.title),
                    (p.line_page.id, p.line_page.title)] + [(x.id, x.title) for x in p.pages]
        else:
            refs = []
        for pid, title in refs:
            candidates.append((pid, title))
            candidates += [(pid, alias) for alias in sel.PAGE_TITLE_ALIASES.get(pid, ())]
        for pid, title in candidates:
            heading = page.locator(sel.PAGE_HEADING).filter(has_text=_label_rx(title)).filter(visible=True)
            if heading.count():
                return pid, title
        return None, ""

    def _act(self, page, page_id: str) -> None:
        plan = self.plan
        if page_id == "confirmation":
            self._read_confirmation(page)
            return
        if page_id == plan.review_page.id:
            if self.filled_visit.get(page_id) != self.visit:
                self.filled_visit[page_id] = self.visit
                self.state = BotState.REVIEW
                self._highlight_submit(page)
                self.log("review", "Check every section, then click Submit yourself. The bot does not submit.")
            return
        if page_id == plan.line_page.id:
            self._act_lines(page)
            return
        target = next((p for p in plan.all_pages() if p.id == page_id), None)
        if target and (self.filled_visit.get(page_id) != self.visit or self._force):
            self.filled_visit[page_id] = self.visit
            self.fill_page(page, target, force=self._force)
            self._force = False

    def _act_lines(self, page) -> None:
        plan = self.plan
        scope = self._page_scope(page, plan.line_page.title)
        saved = self._saved_rows(page)
        if self._force:
            self._force = False
            self._fill_line(page, scope, self.line_index, force=True)
            return
        if not self._line_form_blank(scope):
            return  # a line is in the form: the person is checking it, or typing
        if saved is not None:
            index = saved
        else:
            index = self.filled_line + 1 if self.filled_line is not None else self.line_index
        self.line_index = index
        if index >= len(plan.lines):
            if self.filled_line != index:
                self.filled_line = index
                self.message = f"All {len(plan.lines)} line(s) are saved. Click Save Item & Continue (with the form empty)."
                self.log("lines_done", f"{len(plan.lines)} line(s)")
            return
        if self.filled_line == index and saved is None:
            return
        self._fill_line(page, scope, index)

    def _fill_line(self, page, scope, index: int, force: bool = False) -> None:
        line = self.plan.lines[index]
        self.filled_line = index
        self.line_index = index
        report = self.fill_fields(page, scope, line.fields, self.plan.line_page.id, self.plan.line_page.title,
                                  line_no=line.line_no, force=force)
        last = index == len(self.plan.lines) - 1
        self.message = (f"Line {line.line_no} of {len(self.plan.lines)} filled. Check it, then click "
                        + ("Save Item & Continue." if last else "Save & Add Another."))
        self._summarize(report)

    # Filling ----------------------------------------------------------------------------------------
    def fill_page(self, page, target: PlanPage, force: bool = False) -> PageReport:
        page_scope = self._page_scope(page, target.title)
        report = PageReport(target.id, target.title)
        self.state = BotState.FILLING
        self.log("fill_page", target.title + (" (again)" if force else ""))
        for section in target.sections:
            scope = self._section_scope(page_scope, section.title) if section.title else page_scope
            part = self.fill_fields(page, scope, section.fields, target.id, target.title, force=force, report=False)
            report.fields += part.fields
        self.reports.append(report)
        self._summarize(report)
        hint = self._page_hint(target.id)
        if hint:
            self.message += " " + hint
        return report

    def fill_fields(self, page, scope, fields: list[PlanField], page_id: str, title: str, line_no: Optional[int] = None,
                    force: bool = False, report: bool = True) -> PageReport:
        rep = PageReport(page_id, title, line_no)
        self.state = BotState.FILLING
        if line_no is not None:
            self.log("fill_line", f"line {line_no}" + (" (again)" if force else ""))
        for f in fields:
            rep.fields.append(self._fill_one(page, scope, f, force))
        if report:
            self.reports.append(rep)
        self.state = BotState.WATCHING
        return rep

    def _summarize(self, rep: PageReport) -> None:
        filled, kept = rep.count("filled"), rep.count("already")
        bad = [f for f in rep.fields if not f.ok]
        where = rep.title + (f" · line {rep.line_no}" if rep.line_no else "")
        self.log("page_done", f"{where}: {filled} filled, {kept} already right, {len(bad)} to check",
                 level="INFO" if not bad else "WARNING")
        if rep.line_no is None:
            self.message = f"{rep.title}: {filled} filled" + (f", {kept} already right" if kept else "") + "."
        if bad:
            self.message += f" {len(bad)} to check (see the panel list). Then click Next."
        elif rep.line_no is None:
            self.message += " Check the page, then click Next."

    def _page_hint(self, page_id: str) -> str:
        if page_id == "dtype" and self.plan and self.plan.batched:
            return "After Next, answer Yes on the batching pop-up (Prep Studio confirmed the dispute qualifies)."
        return ""

    def _fill_one(self, page, scope, f: PlanField, force: bool) -> FieldResult:
        expected = f.shown()
        if f.key in sel.NOT_ON_PORTAL:
            return FieldResult(f.key, f.label, expected, "", "skipped", "answered by the person or set by the portal")
        if f.blank and f.type not in ("check",):
            return FieldResult(f.key, f.label, expected, "", "blank")
        try:
            loc = self._locate(scope, f)
        except Exception as exc:
            msg = str(exc).split("\n")[0]
            self.log("field_not_found", f.key, level="WARNING")
            return FieldResult(f.key, f.label, expected, "", "not_found", msg)
        try:
            result = self._set(page, loc, f, force)
        except UnsafeClick:
            raise
        except Exception as exc:
            msg = str(exc).split("\n")[0]
            self.log("field_error", f"{f.key}: {type(exc).__name__}", level="ERROR")
            return FieldResult(f.key, f.label, expected, "", "error", msg)
        level = "INFO" if result.ok else "WARNING"
        self.log("field", f"{f.key} {result.status}", level=level)  # never the value
        return result

    # Locating -----------------------------------------------------------------------------------------
    def _page_scope(self, page, title: str):
        heading = page.locator(sel.PAGE_HEADING).filter(has_text=_label_rx(title)).filter(visible=True).first
        container = heading.locator(sel.PAGE_CONTAINER_XPATH)
        return container if container.count() else page.locator("body")

    def _section_scope(self, scope, title: str):
        t = scope.locator(sel.SECTION_TITLE).filter(has_text=_label_rx(title)).filter(visible=True)
        if not t.count():
            return scope
        box = t.first.locator(sel.SECTION_CONTAINER_XPATH)
        return box if box.count() else scope

    def _locate(self, scope, f: PlanField):
        probe = config.SELECTOR_PROBE_MS
        overrides = sel.FIELD_OVERRIDES.get(f.key, ())
        for candidate in overrides:
            loc = scope.locator(candidate).first
            try:
                loc.wait_for(state="attached", timeout=probe)
                return loc
            except Exception:
                continue
        labels = (f.label, *sel.LABEL_ALIASES.get(f.key, ()))
        grouped = f.type in ("radio", "checkboxes")
        deadline = time.monotonic() + probe / 1000
        while True:
            for text in labels:
                for prefix in (False, True):
                    rx = _label_rx(text, prefix)
                    if grouped:
                        for role in ("radiogroup", "group"):
                            loc = scope.get_by_role(role, name=rx).filter(visible=True)
                            if loc.count():
                                return loc.first
                        legend = scope.locator("legend").filter(has_text=rx).filter(visible=True)
                        if legend.count():
                            return legend.first.locator("xpath=ancestor::fieldset[1]")
                    else:
                        loc = scope.get_by_label(rx)
                        if f.type != "file":
                            loc = loc.filter(visible=True)
                        if loc.count():
                            if loc.count() > 1:
                                self.log("ambiguous_label", f"{f.key}: {loc.count()} matches, using the first", level="DEBUG")
                            return loc.first
            if time.monotonic() >= deadline:
                break
            scope.page.wait_for_timeout(200)
        raise FieldNotFound(f"no field labelled {f.label[:60]!r} on this page")

    # Setting ------------------------------------------------------------------------------------------
    def _set(self, page, loc, f: PlanField, force: bool) -> FieldResult:
        if f.type == "file":
            return self._set_file(loc, f, force)
        if f.type == "radio":
            return self._set_radio(loc, f, force)
        if f.type == "checkboxes":
            return self._set_checks(loc, f)
        if f.type == "check":
            return self._set_check(loc, f)
        tag = loc.evaluate("e => e.tagName.toLowerCase()")
        if f.type == "select" or tag == "select":
            return self._set_select(page, loc, f, force)
        return self._set_text(page, loc, f, force)

    def _set_text(self, page, loc, f: PlanField, force: bool) -> FieldResult:
        value = "; ".join(f.value) if isinstance(f.value, list) else str(f.value)
        current = loc.input_value()
        same = (_norm_money(current) == _norm_money(value)) if f.type == "money" else _norm(current) == _norm(value)
        if same:
            return FieldResult(f.key, f.label, value, current, "already")
        if current.strip() and not force:
            return FieldResult(f.key, f.label, value, current, "differs", "left as it is; use Fill this page again to replace")
        self._assert_safe(loc)
        loc.fill(value)
        if (loc.get_attribute("role") or "") == "combobox":
            option = page.get_by_role("option", name=_label_rx(value)).first
            try:
                option.wait_for(state="visible", timeout=config.SELECTOR_PROBE_MS)
                self._assert_safe(option)
                option.click()
            except UnsafeClick:
                raise
            except Exception:
                pass
        actual = loc.input_value()
        ok = (_norm_money(actual) == _norm_money(value)) if f.type == "money" else _norm(actual) == _norm(value)
        return FieldResult(f.key, f.label, value, actual, "filled" if ok else "differs", "" if ok else "the portal changed the value")

    def _choices(self, f: PlanField) -> list[str]:
        out = [str(f.value)]
        if f.alt:
            out.append(f.alt)
        if str(f.value).upper() in US_STATES:
            out.append(US_STATES[str(f.value).upper()])
        return out

    def _set_select(self, page, loc, f: PlanField, force: bool) -> FieldResult:
        choices = self._choices(f)
        wanted = {_norm(c) for c in choices}
        tag = loc.evaluate("e => e.tagName.toLowerCase()")
        if tag != "select":  # a custom combobox: open it and pick the option, never a button
            self._assert_safe(loc)
            loc.click()
            for c in choices:
                option = page.get_by_role("option", name=_label_rx(c)).first
                try:
                    option.wait_for(state="visible", timeout=config.SELECTOR_PROBE_MS)
                    self._assert_safe(option)
                    option.click()
                    return FieldResult(f.key, f.label, f.shown(), c, "filled")
                except UnsafeClick:
                    raise
                except Exception:
                    continue
            return FieldResult(f.key, f.label, f.shown(), "", "not_found", "option not offered")
        current = loc.evaluate("e => e.selectedIndex >= 0 ? [e.value, e.options[e.selectedIndex].text] : ['', '']")
        if {_norm(current[0]), _norm(current[1])} & wanted:
            return FieldResult(f.key, f.label, f.shown(), current[1], "already")
        if current[0] and not force:
            return FieldResult(f.key, f.label, f.shown(), current[1], "differs", "left as it is")
        for how in ("label", "value"):
            for c in choices:
                try:
                    loc.select_option(**{how: c}, timeout=1000)
                    actual = loc.evaluate("e => [e.value, e.options[e.selectedIndex].text]")
                    if {_norm(actual[0]), _norm(actual[1])} & wanted:
                        return FieldResult(f.key, f.label, f.shown(), actual[1], "filled")
                except Exception:
                    continue
        return FieldResult(f.key, f.label, f.shown(), current[1], "not_found", "no option matches " + " / ".join(choices))

    def _option(self, group, text: str):
        for prefix in (False, True):
            opt = group.get_by_label(_label_rx(text, prefix))
            if opt.count():
                return opt.first
            opt = group.get_by_role("radio", name=_label_rx(text, prefix))
            if opt.count():
                return opt.first
            opt = group.get_by_role("checkbox", name=_label_rx(text, prefix))
            if opt.count():
                return opt.first
        return None

    def _set_radio(self, group, f: PlanField, force: bool) -> FieldResult:
        target = None
        for c in self._choices(f):
            target = self._option(group, c)
            if target is not None:
                break
        if target is None:
            return FieldResult(f.key, f.label, f.shown(), "", "not_found", "option not offered")
        if target.is_checked():
            return FieldResult(f.key, f.label, f.shown(), f.shown(), "already")
        checked = group.locator("input[type='radio']:checked, [role='radio'][aria-checked='true']")
        if checked.count() and not force:
            other = checked.first.evaluate("e => (e.labels && e.labels[0] ? e.labels[0].innerText : e.getAttribute('aria-label') || e.value || '')")
            return FieldResult(f.key, f.label, f.shown(), other.strip(), "differs", "left as it is")
        self._assert_safe(target)
        target.check()
        return FieldResult(f.key, f.label, f.shown(), f.shown() if target.is_checked() else "", "filled" if target.is_checked() else "error")

    def _set_checks(self, group, f: PlanField) -> FieldResult:
        missing, done = [], []
        for item in f.value or []:
            box = self._option(group, item)
            if box is None:
                missing.append(item)
                continue
            if not box.is_checked():
                self._assert_safe(box)
                box.check()
                done.append(item)
        status = "not_found" if missing else ("filled" if done else "already")
        return FieldResult(f.key, f.label, f.shown(), f.shown(), status, ("not offered: " + "; ".join(missing)) if missing else "")

    def _set_check(self, loc, f: PlanField) -> FieldResult:
        want = f.value is True
        is_on = loc.is_checked()
        if is_on == want:
            return FieldResult(f.key, f.label, f.shown(), f.shown(), "already" if want else "blank")
        if not want:
            return FieldResult(f.key, f.label, f.shown(), "Ticked", "differs", "ticked on the portal; Prep Studio leaves it unticked")
        self._assert_safe(loc)
        loc.check()
        return FieldResult(f.key, f.label, f.shown(), "Tick" if loc.is_checked() else "", "filled" if loc.is_checked() else "error")

    def _set_file(self, loc, f: PlanField, force: bool) -> FieldResult:
        paths = [self.files.get(doc.file_id) for doc in f.files]
        if not paths or any(p is None or not p.is_file() for p in paths):
            return FieldResult(f.key, f.label, f.shown(), "", "error", "document not downloaded")
        names = loc.evaluate("e => Array.from(e.files || []).map(x => x.name)")
        wanted = [p.name for p in paths]
        if sorted(names) == sorted(wanted):
            return FieldResult(f.key, f.label, ", ".join(wanted), ", ".join(names), "already")
        if names and not force:
            return FieldResult(f.key, f.label, ", ".join(wanted), ", ".join(names), "differs", "other files attached; left as they are")
        self._assert_safe(loc)
        loc.set_input_files([str(p) for p in paths])
        names = loc.evaluate("e => Array.from(e.files || []).map(x => x.name)")
        self.log("attach", f"{f.key}: {len(paths)} file(s), {sum(p.stat().st_size for p in paths) / 1024:.0f} KB")
        ok = sorted(names) == sorted(wanted)
        return FieldResult(f.key, f.label, ", ".join(wanted), ", ".join(names), "filled" if ok else "error")

    # Safety -------------------------------------------------------------------------------------------
    def _assert_safe(self, loc) -> None:
        """Refuse anything that is not a form input or an option of a list (HITL: the person navigates)."""
        info = loc.evaluate(
            """(e, [never, words]) => {
                 const tag = e.tagName.toLowerCase(), type = (e.getAttribute('type') || '').toLowerCase();
                 const role = (e.getAttribute('role') || '').toLowerCase();
                 const text = (e.innerText || e.value || e.getAttribute('aria-label') || '').trim();
                 const input = (tag === 'input' && !['submit', 'button', 'reset', 'image'].includes(type)) || tag === 'select' || tag === 'textarea';
                 const option = role === 'option' || role === 'combobox' || role === 'radio' || role === 'checkbox' || tag === 'option';
                 let blocked = never.some(s => { try { return e.matches(s); } catch (x) { return false; } });
                 if (!input && new RegExp(words, 'i').test(text)) blocked = true;
                 return { ok: (input || option) && !(blocked && !input), tag, type, role, text: text.slice(0, 60) };
               }""",
            [list(sel.NEVER_CLICK), sel.NAV_WORDS],
        )
        if not info["ok"]:
            self.log("blocked", f"refused to touch <{info['tag']} type={info['type']} role={info['role']}>", level="ERROR")
            raise UnsafeClick(f"The bot only fills inputs. It refused <{info['tag']}> {info['text']!r}.")

    # Review and confirmation --------------------------------------------------------------------------
    def _highlight_submit(self, page) -> None:
        for candidate in sel.SUBMIT_BUTTON:
            loc = page.locator(candidate).filter(visible=True)
            if loc.count():
                loc.first.evaluate("e => { e.scrollIntoView({block: 'center'}); e.style.outline = '4px solid #F59E0B'; e.style.outlineOffset = '3px'; }")
                break
        self.message = "Review & Submit: check every section, then click Submit yourself."

    def _read_confirmation(self, page) -> None:
        if self.confirmation:
            return
        text = ""
        for candidate in sel.CONFIRMATION_NUMBER:
            loc = page.locator(candidate).filter(visible=True)
            if loc.count():
                text = loc.first.inner_text().strip()
                break
        match = re.search(r"DISP-\d+", text)
        if match and CONFIRMATION_PATTERN.fullmatch(match.group(0)):
            self.confirmation = match.group(0)
            self.state = BotState.SUBMITTED_BY_HUMAN
            self.message = f"Submitted: {self.confirmation}. In the cockpit, save the portal PDF and mark the dispute as filed."
            self.log("human_submitted", self.confirmation)

    def capture_pdf(self) -> bytes:
        """The page on screen (the portal confirmation) as a PDF, like Save as PDF."""
        page = self.portal_page()
        if page is None:
            raise BotError("The portal tab is closed.")
        cdp = self.context.new_cdp_session(page)
        try:
            import base64
            out = cdp.send("Page.printToPDF", {"printBackground": True, "preferCSSPageSize": True})
            return base64.b64decode(out["data"])
        finally:
            cdp.detach()

    def mark_filed(self, number: str, pdf: bytes, pdf_name: str, notice_date: str, notice_method: str) -> dict:
        if not self.plan or not self.studio:
            raise BotError("No dispute is loaded.")
        result = self.studio.mark_filed(self.plan.id, number, pdf, pdf_name, notice_date, notice_method)
        delete_files(self.plan.id, self.files_dir)
        done = self.plan.id
        self.clear()
        self.message = f"{done} marked as filed in Prep Studio. Enter the next reference number to start another."
        return result

    # Status -------------------------------------------------------------------------------------------
    def status(self) -> dict:
        plan = self.plan
        last = self.reports[-1] if self.reports else None
        to_check = [f"{f.label.rstrip(':')[:48]}: {f.note or f.status}" for f in (last.fields if last else []) if not f.ok]
        minutes = int((time.time() - self.started_at) / 60) if self.started_at else 0
        return {
            "state": self.state.value, "dispute": plan.id if plan else "", "kind": plan.kind if plan else "",
            "provider": plan.provider_name if plan else "", "payer": plan.plan_name if plan else "",
            "lines": len(plan.lines) if plan else 0, "line": (self.line_index + 1) if plan else 0,
            "page_id": self.page_id or "", "page_title": self.page_title, "message": self.message, "error": self.error,
            "problems": list(self.problems), "to_check": to_check, "confirmation": self.confirmation or "",
            "minutes": minutes, "studio": self.studio.hello.email if self.studio and self.studio.hello else "",
            "reports": [r.to_dict() for r in self.reports[-12:]], "portal_open": self.portal_page() is not None,
        }

    def _update_overlay(self, page) -> None:
        s = self.status()
        plan = self.plan
        if plan:
            where = s["page_title"] or "Waiting for a form page"
            if s["page_id"] == plan.line_page.id:
                where += f" · line {min(s['line'], s['lines'])} of {s['lines']}"
            tone = "err" if s["problems"] else ("warn" if s["to_check"] else "ok")
            panel = {"dispute": plan.id, "sub": f"{plan.plan_name} · {plan.kind} · {where}", "message": s["message"],
                     "problems": s["problems"] or s["to_check"], "tone": tone, "lines": len(plan.lines) > 1,
                     "hint": f"Portal session: {s['minutes']} min used of {config_session_minutes(self)}." if s["minutes"] >= 40 else ""}
        else:
            panel = {"message": self.message or "Click Start a Dispute, then enter the Prep Studio reference number here.",
                     "tone": "", "problems": []}
        try:
            page.evaluate("s => window.__idrCockpitUpdate && window.__idrCockpitUpdate(s)", panel)
        except Exception:
            pass

    def _saved_rows(self, page) -> Optional[int]:
        for table, rows in sel.LINE_SAVED_ROWS:
            try:
                if page.locator(table).count():
                    return page.locator(rows).count()
            except Exception:
                continue
        return None

    def _line_form_blank(self, scope) -> bool:
        fields = {f.key: f for f in (self.plan.lines[0].fields if self.plan and self.plan.lines else [])}
        for key in sel.LINE_FORM_MARKERS:
            f = fields.get(key)
            if f is None:
                continue
            try:
                loc = self._locate(scope, f)
                if loc.input_value().strip():
                    return False
            except Exception:
                continue
        return True


def config_session_minutes(bot: IDRBot) -> int:
    hello = bot.studio.hello if bot.studio else None
    return hello.session_minutes if hello else 60


# Worker thread --------------------------------------------------------------------------------------
class BotWorker(threading.Thread):
    """Owns IDRBot on its own thread: runs commands from the cockpit, and between them watches the portal."""

    def __init__(self, slow_mo: Optional[int] = None, headless: Optional[bool] = None, profile_dir: Optional[Path] = None,
                 studio_url: Optional[str] = None):
        super().__init__(name="idr-bot", daemon=True)
        self.commands: "queue.Queue[tuple]" = queue.Queue()
        self.logs: "queue.Queue[dict]" = queue.Queue()
        self.kwargs = {"slow_mo": slow_mo, "headless": headless, "profile_dir": profile_dir, "studio_url": studio_url}
        self.bot: Optional[IDRBot] = None
        self.snapshot: dict = {"state": BotState.IDLE.value}
        self._stop = threading.Event()

    def call(self, method: str, *args: Any) -> concurrent.futures.Future:
        """Run an IDRBot method on the bot thread. Returns a Future with its result."""
        fut: concurrent.futures.Future = concurrent.futures.Future()
        self.commands.put((method, args, fut))
        return fut

    def shutdown(self) -> None:
        self._stop.set()
        self.commands.put(("close", (), concurrent.futures.Future()))

    def drain_logs(self) -> list[dict]:
        out = []
        while True:
            try:
                out.append(self.logs.get_nowait())
            except queue.Empty:
                return out

    def run(self) -> None:
        purge_local_files()  # documents left by a cockpit that was closed mid-dispute
        self.bot = IDRBot(log=ActionLog(sink=self.logs.put), **self.kwargs)
        while True:
            try:
                method, args, fut = self.commands.get(timeout=config.OPERATOR_POLL_MS / 1000)
            except queue.Empty:
                self._tick()
                continue
            if fut.set_running_or_notify_cancel():
                try:
                    fut.set_result(getattr(self.bot, method)(*args))
                except Exception as exc:
                    self.bot.log("command_error", f"{method}: {type(exc).__name__}", level="ERROR")
                    fut.set_exception(exc)
            self._tick()
            if self._stop.is_set():
                self.snapshot = {**self.snapshot, "state": BotState.CLOSED.value}
                return

    def _tick(self) -> None:
        try:
            self.snapshot = self.bot.tick()
        except Exception as exc:
            self.snapshot = {**self.snapshot, "error": str(exc)}
