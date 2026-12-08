"""IDR Cockpit: the US desk co-pilot, as a page in the bot's own Chrome window.

Run:  python cockpit.py          (Start IDR Cockpit.bat does this)
      python cockpit.py --demo   (starts in Demo mode)

There is no web server and nothing listens on a network port. The cockpit screen is a local file
(ui/cockpit.html) in the bot's Chrome window. Its buttons reach Python only through a Playwright
binding on that one tab; Python draws the screen with page.evaluate. One thread runs it all:
handle the screen's events, watch the portal (IDRBot.tick), redraw.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
from collections import deque
from datetime import date
from pathlib import Path
from typing import Any, Optional

import config
from bot_engine import ActionLog, IDRBot, check_portal_url, purge_local_files
from models import CONFIRMATION_PATTERN

UI_FILE = config.BASE_DIR / "ui" / "cockpit.html"
MAX_PDF_BYTES = 50 * 1024 * 1024


class CockpitApp:
    def __init__(self, demo: bool = False, headless: Optional[bool] = None, profile_dir: Optional[Path] = None,
                 slow_mo: Optional[int] = None, files_dir: Path = config.FILES_DIR, log_dir: Path = config.LOG_DIR):
        self.logs: deque[str] = deque(maxlen=300)
        self.log = ActionLog(sink=self._on_log, log_dir=log_dir)
        self.demo = demo
        self.studio_url_live = config.PREP_STUDIO_URL
        self.portal_url_live = config.PORTAL_URL
        self.bot = IDRBot(log=self.log, slow_mo=slow_mo, headless=headless, profile_dir=profile_dir,
                          studio_url=self.studio_url, files_dir=files_dir)
        self.bot.on_wait = self.render
        self.page = None
        self.events: list[tuple[str, dict]] = []
        self.queue: list[dict] = []
        self.pdf: Optional[tuple[str, bytes]] = None
        self.notice: Optional[dict] = None
        self.busy = ""
        self.portal_confirmed = False  # asked at every start (Live mode)
        self.ledger = None  # the ledger database, read-only (ledger.py)
        self.ledger_error = ""
        self.ledger_ask = False  # show the "choose the ledger file" question
        self._ledger_cache: list[dict] = []
        self.done = False
        self._last = ""

    # URLs for the current mode ----------------------------------------------------------------------
    @property
    def studio_url(self) -> str:
        return config.MOCK_PREP_STUDIO_URL if self.demo else self.studio_url_live

    @property
    def portal_url(self) -> str:
        return config.MOCK_PORTAL_URL if self.demo else self.portal_url_live

    # Start and loop ---------------------------------------------------------------------------------
    def open_ledger(self) -> None:
        """The ledger at the saved or default path. If it is not there, ask the person to choose the file."""
        from ledger import open_configured
        self.ledger, self.ledger_error = open_configured()
        self.ledger_ask = self.ledger is None
        if self.ledger:
            self.log("ledger_connected", f"{self._read_ledger_tables()} table(s)")
        else:
            self.log("ledger_missing", "not at the saved path; asking the person", level="WARNING")

    def _use_ledger(self, path: str) -> None:
        from ledger import Ledger
        path = path.strip().strip('"').strip()
        if not path:
            raise ValueError("Choose the ledger file, or paste its full path.")
        new = Ledger(path)
        if self.ledger:
            self.ledger.close()
        self.ledger, self.ledger_error, self.ledger_ask = new, "", False
        config.save_settings({"IDR_LEDGER_DB": str(new.path)})  # remembered for next time
        self.log("ledger_connected", f"{self._read_ledger_tables()} table(s)")
        self.ok(f"Ledger connected (read-only): {new.path}")

    def do_ledger_browse(self, data: dict) -> None:
        from ledger import choose_file_dialog
        start = str(config.LEDGER_DB_PATH.parent)
        path = choose_file_dialog(start)
        if not path:
            raise ValueError("No file chosen. Choose the ledger file, or paste its full path." if os.name == "nt"
                             else "The file window is only on Windows. Paste the full path of the ledger file.")
        self._use_ledger(path)

    def do_ledger_path(self, data: dict) -> None:
        self._use_ledger(str(data.get("path", "")))

    def do_ledger_skip(self, data: dict) -> None:
        self.ledger_ask = False
        self.ok("Working without the ledger for now. Choose it any time under Connect.")

    def do_ledger_change(self, data: dict) -> None:
        self.ledger_ask = True

    def do_ledger_report(self, data: dict) -> None:
        if not self.ledger:
            raise ValueError("Connect the ledger first.")
        out = config.STATE_DIR / "ledger-structure.txt"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.ledger.structure_report(), encoding="utf-8")
        if os.name == "nt":
            import subprocess
            subprocess.Popen(["notepad", str(out)])
        self.ok(f"Ledger structure saved (table and column names only, no data): {out}")

    def start(self) -> None:
        self.open_ledger()
        self.bot.start()
        self.page = self.bot.first_page
        self.page.expose_binding("cockpit", self._on_screen)  # this tab only
        self.page.goto(UI_FILE.as_uri())
        self.page.on("close", lambda _: setattr(self, "done", True))
        self.bot.context.on("close", lambda _: setattr(self, "done", True))
        self.render(force=True)

    def run(self) -> None:
        self.start()
        try:
            while not self.done:
                self.step()
                try:
                    self.page.wait_for_timeout(config.OPERATOR_POLL_MS // 2)  # also delivers the screen's clicks
                except Exception:
                    break
        finally:
            if self.ledger:
                self.ledger.close()
            self.bot.close()

    def step(self) -> None:
        while self.events and not self.done:
            action, data = self.events.pop(0)
            self.handle(action, data)
        if not self.done:
            self.bot.tick()
            self.render()

    # The screen ---------------------------------------------------------------------------------------
    def _on_screen(self, source, action, data=None) -> None:
        # Runs inside Playwright's event dispatch: only queue.
        if isinstance(action, str):
            self.events.append((action, data if isinstance(data, dict) else {}))

    def _on_log(self, e: dict) -> None:
        if e["level"] != "DEBUG":
            self.logs.append(f"{e['ts'][11:]}  {e['level']:<7} {e['action']}: {e['detail']}")

    def handle(self, action: str, data: dict) -> None:
        handler = getattr(self, "do_" + re.sub(r"\W", "", action), None)
        if handler is None:
            return
        self.notice = None
        self.busy = data.get("_busy", "")
        self.render()
        try:
            handler(data)
        except Exception as exc:
            self.notice = {"kind": "error", "text": str(exc).split("\n")[0]}
        finally:
            self.busy = ""
            self.render()

    def ok(self, text: str) -> None:
        self.notice = {"kind": "ok", "text": text}

    # Actions ------------------------------------------------------------------------------------------
    def do_mode(self, data: dict) -> None:
        demo = bool(data.get("demo"))
        if demo == self.demo:
            return
        self.bot.clear()
        self.bot.studio = None
        self.queue, self.pdf = [], None
        self.demo = demo
        self.bot.studio_url = self.studio_url
        self.bot.portal_host = None
        self.portal_confirmed = False  # Live mode asks for the portal again
        self.ok("Demo mode: a local Prep Studio and a local copy of the form, synthetic data only." if demo
                else "Live mode: your Prep Studio and the CMS portal.")

    def do_set_portal(self, data: dict) -> None:
        """The launch question: which website the person files on. Any https site; the bot fills only there."""
        url = str(data.get("url", "")).strip()
        if url and "://" not in url:
            url = "https://" + url
        host = check_portal_url(url)
        self.portal_url_live = url
        self.portal_confirmed = True
        config.save_settings({"IDR_PORTAL_URL": url})  # offered next time
        self.bot.open_portal(url)
        self.ok(f"Portal: {host}. The bot fills dispute data only on pages of {host}. "
                "Sign in there, click Start a Dispute, then enter the reference number in the panel.")

    def do_change_portal(self, data: dict) -> None:
        self.portal_confirmed = False

    def do_settings(self, data: dict) -> None:
        studio = str(data.get("studio_url", "")).strip()
        if studio:
            from prep_studio import check_studio_url
            check_studio_url(studio)
        config.save_settings({"IDR_PREP_STUDIO_URL": studio})
        self.studio_url_live = studio or self.studio_url_live
        if not self.demo:
            self.bot.studio = None
            self.bot.studio_url = self.studio_url
        self.ok("Settings saved.")

    def do_connect(self, data: dict) -> None:
        if not self.studio_url:
            raise ValueError("Paste the Prep Studio web app URL in Settings first.")
        hello = self.bot.connect_studio(self.studio_url)
        self.queue = [q.model_dump(by_alias=True) for q in self.bot.studio_queue()]
        self.page.bring_to_front()
        self.ok(f"Prep Studio connected: {hello.email} ({hello.role}).")

    def do_portal(self, data: dict) -> None:
        if not self.demo and not self.portal_confirmed:
            self.portal_confirmed = False
            raise ValueError("Enter the portal's web address first.")
        self.bot.open_portal(self.portal_url)
        self.ok("Portal opened in the next tab. Sign in, click Start a Dispute, then enter the reference number in the panel.")

    def do_queue(self, data: dict) -> None:
        self.queue = [q.model_dump(by_alias=True) for q in self.bot.studio_queue()]

    def do_use(self, data: dict) -> None:
        plan = self.bot.load_reference(str(data.get("id", "")))
        page = self.bot.portal_page()
        if page is not None:
            page.bring_to_front()
        self.ok(f"{plan.id} loaded. Go to the portal tab: the bot fills each page you open.")

    def do_refill(self, data: dict) -> None:
        self.bot.refill()

    def do_line(self, data: dict) -> None:
        self.bot.set_line(self.bot.line_index + (1 if data.get("step") == 1 else -1))

    def do_clear(self, data: dict) -> None:
        self.bot.clear()
        self.pdf = None

    def do_pdf_capture(self, data: dict) -> None:
        page = self.bot.portal_page()
        if page is None:
            raise ValueError("Open the portal first.")
        page.bring_to_front()
        pdf = self.bot.capture_pdf()
        self.page.bring_to_front()
        self.pdf = (f"Notice of IDR Initiation - {self.bot.plan.id if self.bot.plan else 'dispute'}.pdf", pdf)
        self.ok(f"Portal page saved as PDF ({len(pdf) // 1024} KB).")

    def do_pdf_upload(self, data: dict) -> None:
        raw = base64.b64decode(str(data.get("data", "")))
        if not raw.startswith(b"%PDF") or len(raw) > MAX_PDF_BYTES:
            raise ValueError("That file is not a PDF (or is larger than 50 MB).")
        self.pdf = (Path(str(data.get("name") or "Notice.pdf")).name, raw)
        self.ok(f"PDF ready: {self.pdf[0]}.")

    def do_mark_filed(self, data: dict) -> None:
        number = str(data.get("number", "")).strip().upper()
        notice_date = str(data.get("date", ""))
        method = str(data.get("method", ""))
        if not self.bot.plan:
            raise ValueError("No dispute is loaded.")
        if not CONFIRMATION_PATTERN.fullmatch(number):
            raise ValueError("Enter the portal dispute number, like DISP-1234567.")
        if not self.pdf:
            raise ValueError("Save or upload the Notice of IDR Initiation PDF first.")
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", notice_date) or notice_date > date.today().isoformat():
            raise ValueError("Enter the date the notice was sent to the other party (not in the future).")
        methods = self.bot.studio.hello.nip_methods if self.bot.studio and self.bot.studio.hello else []
        if method not in methods:
            raise ValueError("Pick how the notice was sent: " + ", ".join(methods))
        done = self.bot.plan.id
        self.bot.mark_filed(number, self.pdf[1], self.pdf[0], notice_date, method)
        self.pdf = None
        self.queue = [q.model_dump(by_alias=True) for q in self.bot.studio_queue()]
        self.ok(f"{done} marked as filed ({number}). Its documents were deleted from this computer.")

    # Drawing ------------------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        hello = self.bot.studio.hello if self.bot.studio and self.bot.studio.hello else None
        return {
            "demo": self.demo, "studioUrl": self.studio_url_live, "portalUrl": self.portal_url_live,
            "askPortal": not self.demo and not self.portal_confirmed, "portalHost": self.bot.portal_host or "",
            "browser": {"chrome": "Chrome", "msedge": "Edge"}.get(config.BROWSER_CHANNEL, "Chromium"),
            "askLedger": self.ledger_ask and not self.demo,
            "ledger": {"connected": bool(self.ledger), "path": str(self.ledger.path) if self.ledger else "",
                       "defaultPath": str(config.LEDGER_DB_PATH), "error": self.ledger_error,
                       "tables": self._ledger_tables()},
            "connected": bool(hello), "who": f"{hello.email} ({hello.role})" if hello else "",
            "nipMethods": hello.nip_methods if hello else [], "queue": self.queue,
            "bot": self.bot.status(), "pdf": {"name": self.pdf[0], "kb": len(self.pdf[1]) // 1024} if self.pdf else None,
            "notice": self.notice, "busy": self.busy, "today": date.today().isoformat(), "logs": list(self.logs)[-150:],
        }

    def _ledger_tables(self) -> list[dict]:
        return self._ledger_cache if self.ledger else []

    def _read_ledger_tables(self) -> int:
        """Read the table list once when the ledger connects (the screen redraws often)."""
        try:
            self._ledger_cache = [{"name": t.name, "kind": t.kind, "rows": t.rows, "columns": len(t.columns)}
                                  for t in self.ledger.tables()]
        except Exception:
            self._ledger_cache = []
        return len(self._ledger_cache)

    def render(self, force: bool = False) -> None:
        if self.page is None or self.page.is_closed():
            return
        s = self.state()
        key = json.dumps(s, sort_keys=True, default=str)
        if key == self._last and not force:
            return
        self._last = key
        try:
            self.page.evaluate("s => window.render && window.render(s)", s)
        except Exception:
            pass


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="IDR Cockpit: US desk co-pilot")
    parser.add_argument("--demo", action="store_true", help="start in Demo mode (local Prep Studio and form)")
    parser.add_argument("--check", action="store_true", help="check this PC (Chrome, its policies) and print a report for IT")
    args = parser.parse_args(argv)
    if args.check:
        from diagnose import report
        print(report())
        return 0
    purge_local_files()  # documents left by a cockpit that was closed mid-dispute; old logs
    from diagnose import browser_name
    print(f"IDR Cockpit is starting in {browser_name(config.BROWSER_CHANNEL)}. Close that window (or this one) to stop.")
    app = CockpitApp(demo=args.demo)
    try:
        app.run()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        message = str(exc).split("\n")[0]
        print("\n  The cockpit could not start:\n\n  " + message + "\n")
        try:
            config.LOG_DIR.mkdir(parents=True, exist_ok=True)
            (config.LOG_DIR / "startup-error.txt").write_text(message + "\n", encoding="utf-8")
        except OSError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
