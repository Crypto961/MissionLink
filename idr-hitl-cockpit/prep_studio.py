"""Bridge to the IDR Prep Studio web app, through the bot's own signed-in browser tab.

Prep Studio is a Google Apps Script web app. Its page calls the server with google.script.run, and
so does this bridge: it opens the web app in a tab, waits until the person is signed in to Google,
finds the frame that has google.script.run, and calls the same server functions. Prep Studio checks
the Users-tab role on every call, so only US Members and Admins get data.

Only the functions in config.PREP_STUDIO_FUNCTIONS can be called. Runs on the cockpit thread.
"""
from __future__ import annotations

import base64
import re
import shutil
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

import config
from models import FillPlan, Hello, PlanFile, QueueItem


class StudioError(RuntimeError):
    pass


class StudioNotAllowed(StudioError):
    pass


_CALL_JS = """
([fn, args]) => new Promise((resolve, reject) => {
  let runner = google.script.run
    .withSuccessHandler(v => resolve(v === undefined ? null : v))
    .withFailureHandler(e => reject(new Error((e && e.message) || String(e))));
  runner[fn].apply(runner, args);
})
"""

_HAS_RUN_JS = "() => typeof google === 'object' && !!google.script && !!google.script.run"


def check_studio_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme == "file":
        return
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in config.PREP_STUDIO_HOSTS or not parsed.path.startswith(("/macros/", "/a/")):
        raise StudioNotAllowed(f"{url} is not a Prep Studio web app URL (https://script.google.com/macros/s/.../exec)")


def safe_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return cleaned or "document"


class PrepStudio:
    """Calls Prep Studio's bot functions from a Playwright page. Use from one thread only."""

    def __init__(self, page, url: str, log: Callable[..., None]):
        check_studio_url(url)
        self.page = page
        self.url = url
        self.log = log
        self.hello: Optional[Hello] = None

    def connect(self, timeout_ms: int = config.LOGIN_TIMEOUT_MS, on_wait: Optional[Callable[[], None]] = None) -> Hello:
        """Open the web app and wait (minutes, for Google sign-in) until its script frame is ready."""
        self.log("studio_open", self.url)
        self.page.goto(self.url, wait_until="domcontentloaded")
        self.log("studio_wait", f"sign in to Google in the browser if asked (up to {timeout_ms // 1000}s)")
        deadline_ms = timeout_ms
        waited = 0
        step = config.OPERATOR_POLL_MS
        while waited <= deadline_ms:
            if self._frame() is not None:
                break
            if on_wait:
                on_wait()  # lets the cockpit screen show that it is waiting for sign-in
            self.page.wait_for_timeout(step)
            waited += step
        else:
            raise StudioError("Prep Studio did not open. Sign in with your work Google account in the bot's browser, then try again.")
        try:
            self.hello = Hello.model_validate(self.call("botHello"))
        except StudioError as exc:
            raise StudioError(f"Prep Studio refused the cockpit: {exc} "
                              "(the bot needs a US Member or Admin account and Prep Studio v4.2 with the bot functions)") from exc
        if self.hello.api != config.PREP_STUDIO_API:
            raise StudioError(f"Prep Studio bot API {self.hello.api}, cockpit expects {config.PREP_STUDIO_API}.")
        self.log("studio_ready", f"{self.hello.email} ({self.hello.role})")
        return self.hello

    def _frame(self):
        for frame in self.page.frames:
            try:
                if frame.evaluate(_HAS_RUN_JS):
                    return frame
            except Exception:
                continue
        return None

    def call(self, fn: str, *args: Any) -> Any:
        if fn not in config.PREP_STUDIO_FUNCTIONS:
            raise StudioNotAllowed(f"The cockpit may not call {fn} in Prep Studio")
        frame = self._frame()
        if frame is None:
            raise StudioError("The Prep Studio tab is closed or signed out. Connect again.")
        self.log("studio_call", fn + (f" {args[0]}" if args and isinstance(args[0], str) else ""), level="DEBUG")
        try:
            return frame.evaluate(_CALL_JS, [fn, list(args)])
        except Exception as exc:
            message = re.sub(r"^(Frame\.evaluate:\s*)?(Error:\s*)*", "", str(exc).split("\n")[0])
            raise StudioError(message) from exc

    # Bot functions -------------------------------------------------------------------------------
    def queue(self, status: str = "") -> list[QueueItem]:
        rows = self.call("botQueue", status) if status else self.call("botQueue")
        return [QueueItem.model_validate(r) for r in rows or []]

    def plan(self, dispute_id: str) -> FillPlan:
        return FillPlan.model_validate(self.call("botFillPlan", dispute_id))

    def download(self, plan: FillPlan, root: Path = config.FILES_DIR) -> dict[str, Path]:
        """Every document of the plan into root/<dispute>/<fileId>/<name>. Returns file_id -> path."""
        folder = root / safe_name(plan.id)
        shutil.rmtree(folder, ignore_errors=True)
        out: dict[str, Path] = {}
        for doc in plan.documents():
            out[doc.file_id] = self._download_one(plan.id, doc, folder)
        return out

    def _download_one(self, dispute_id: str, doc: PlanFile, folder: Path) -> Path:
        target = folder / safe_name(doc.file_id) / safe_name(doc.name or doc.file_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        offset, size = 0, None
        with target.open("wb") as fh:
            while True:
                chunk = self.call("botFileChunk", dispute_id, doc.file_id, offset)
                data = base64.b64decode(chunk["data"])
                fh.write(data)
                offset += len(data)
                size = chunk["size"]
                if chunk["done"] or not data:
                    break
        if size is not None and offset != size:
            raise StudioError(f"{doc.name}: got {offset} of {size} bytes")
        self.log("download", f"{doc.file_id} ({offset / 1024:.0f} KB)")  # file names can hold patient names: not logged
        return target

    def mark_filed(self, dispute_id: str, portal_number: str, pdf: bytes, pdf_name: str,
                   notice_date: str, notice_method: str) -> dict:
        portal_pdf = {"name": pdf_name, "mimeType": "application/pdf", "data": base64.b64encode(pdf).decode()}
        result = self.call("markFiled", dispute_id, portal_number, portal_pdf,
                           {"date": notice_date, "method": notice_method})
        self.log("marked_filed", f"{dispute_id} {portal_number}; notice {notice_date} by {notice_method}")
        return result


def delete_files(dispute_id: str, root: Path = config.FILES_DIR) -> None:
    """Remove a dispute's downloaded documents (they are copies of Prep Studio's Drive files)."""
    shutil.rmtree(root / safe_name(dispute_id), ignore_errors=True)
