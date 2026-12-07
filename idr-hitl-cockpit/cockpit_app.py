"""IDR Cockpit: the US desk co-pilot screen, in Prep Studio's look.

UI only. The bot (bot_engine.py) runs on its own thread and owns the browser; this page sends it
commands and shows what it sees. Prep Studio stays the source of every value.
"""
from __future__ import annotations

import concurrent.futures
from datetime import date

import pandas as pd
import streamlit as st

import config
from bot_engine import BotWorker
from models import CONFIRMATION_PATTERN

st.set_page_config(page_title="IDR Cockpit", page_icon="🧭", layout="wide")

LOGO = config.BASE_DIR / "assets" / "logo.png"  # optional local file; nothing is loaded from the internet
STATUS_STYLE = {
    "filled": ("Filled", "#E3F8F0", "#047857"), "already": ("Already right", "#E3F5FC", "#00658B"),
    "differs": ("Differs: check", "#FEF3DC", "#6B4A00"), "blank": ("Blank in Prep Studio", "#F1F5F9", "#475569"),
    "skipped": ("You answer it", "#F1F5F9", "#475569"), "not_found": ("Not found: fill by hand", "#FDE8E9", "#B91C1C"),
    "error": ("Error: fill by hand", "#FDE8E9", "#B91C1C"),
}

st.markdown("""
<style>
  .block-container { padding-top: 1.2rem; }
  .ps-bar { background:#003B5C; color:#fff; border-radius:12px; padding:12px 18px; display:flex; align-items:center; gap:14px; margin-bottom:14px; }
  .ps-bar img { height:34px; background:#fff; border-radius:6px; padding:2px 6px; }
  .ps-bar .n { font-weight:800; font-size:18px; } .ps-bar .who { margin-left:auto; font-size:12px; color:#C8D6E0; }
  .pill { background:#00A3E0; color:#fff; font-size:11px; font-weight:700; padding:3px 8px; border-radius:999px; }
  .card { background:#fff; border:1px solid #DCE3EA; border-radius:12px; padding:14px 16px; margin-bottom:12px; }
  .kv { color:#475569; font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
  .big { font-size:20px; font-weight:800; color:#003B5C; }
  .badge { padding:2px 8px; border-radius:999px; font-size:12px; font-weight:600; }
  .b-ready { background:#E3F5FC; color:#00658B; } .b-filed { background:#E3F8F0; color:#047857; }
  .b-early { background:#F1F5F9; color:#475569; } .b-late { background:#FDE8E9; color:#B91C1C; } .b-window { background:#FEF3DC; color:#6B4A00; }
  .step { display:inline-block; width:22px; height:22px; border-radius:50%; background:#003B5C; color:#fff; text-align:center; font-weight:700; font-size:12px; line-height:22px; margin-right:6px; }
</style>
""", unsafe_allow_html=True)

ss = st.session_state
ss.setdefault("pending", {})  # name -> Future
ss.setdefault("log_lines", [])
ss.setdefault("queue", None)
ss.setdefault("pdf", None)


@st.cache_resource
def _holder() -> dict:
    return {}


def worker_for(mode: str, studio_url: str, slow_mo: int) -> BotWorker:
    """One bot (one browser) at a time. Switching mode closes the other mode's browser."""
    h = _holder()
    key = (mode, studio_url)
    if h.get("key") != key or not h["worker"].is_alive():
        if h.get("worker"):
            h["worker"].shutdown()
            h["worker"].join(timeout=20)
        profile = config.BROWSER_PROFILE_DIR if mode == "live" else config.BROWSER_PROFILE_DIR.with_name("browser_profile_demo")
        h["worker"] = BotWorker(slow_mo=slow_mo, studio_url=studio_url, profile_dir=profile)
        h["worker"].start()
        h["key"] = key
    return h["worker"]


def run(name: str, method: str, *args) -> None:
    ss.pending[name] = worker.call(method, *args)


def wait(method: str, *args, timeout: float = 120):
    return worker.call(method, *args).result(timeout=timeout)


# Sidebar: mode and settings --------------------------------------------------------------------------
with st.sidebar:
    if LOGO.is_file():
        st.image(str(LOGO), width=160)
    st.subheader("IDR Cockpit")
    mode = st.radio("Mode", ["Live: Prep Studio + CMS portal", "Demo on this computer"],
                    help="Demo uses a local copy of Prep Studio (synthetic disputes) and a local copy of the web form.")
    demo = mode.startswith("Demo")
    with st.expander("Settings", expanded=not demo and not config.PREP_STUDIO_URL):
        studio_in = st.text_input("Prep Studio web app URL", value=config.PREP_STUDIO_URL,
                                  placeholder="https://script.google.com/macros/s/.../exec")
        portal_in = st.text_input("Portal start page", value=config.PORTAL_URL)
        slow_mo = st.slider("Typing speed (ms between actions)", 0, 600, config.SLOW_MO_MS, step=50)
        if st.button("Save settings"):
            config.save_settings({"IDR_PREP_STUDIO_URL": studio_in.strip(), "IDR_PORTAL_URL": portal_in.strip(),
                                  "IDR_SLOW_MO_MS": str(slow_mo)})
            st.success("Saved. Restart the cockpit to use them.")
    studio_url = config.MOCK_PREP_STUDIO_URL if demo else (studio_in.strip() or config.PREP_STUDIO_URL)
    portal_url = config.MOCK_PORTAL_URL if demo else (portal_in.strip() or config.PORTAL_URL)
    st.caption("The bot only fills fields. You click Next, Save & Add Another, answer pop-ups and Submit.")

worker = worker_for("demo" if demo else "live", studio_url, slow_mo)
for e in worker.drain_logs():
    if e["level"] != "DEBUG":
        ss.log_lines.append(f"{e['ts'][11:]}  {e['level']:<7} {e['action']}: {e['detail']}")
ss.log_lines = ss.log_lines[-500:]
snap = worker.snapshot

st.markdown(
    f"<div class='ps-bar'><span class='n'>IDR Cockpit</span><span class='pill'>US desk co-pilot</span>"
    f"{'<span class=pill style=background:#F59E0B>DEMO</span>' if demo else ''}"
    f"<span class='who'>{('Prep Studio: ' + snap['studio']) if snap.get('studio') else 'Prep Studio: not connected'}</span></div>",
    unsafe_allow_html=True)

# Finished background commands ------------------------------------------------------------------------
for name, fut in list(ss.pending.items()):
    if fut.done():
        del ss.pending[name]
        try:
            result = fut.result()
            if name == "connect":
                st.toast(f"Prep Studio connected as {result.email} ({result.role})")
            elif name == "load":
                st.toast(f"Loaded {result.id}")
        except Exception as exc:
            st.error(f"{name}: {exc}")

# Step 1: open the browser ----------------------------------------------------------------------------
left, right = st.columns([5, 7], gap="large")
with left:
    st.markdown("<div class='card'><span class='step'>1</span><b>Open the browser</b><br>"
                "<span class='kv'>Prep Studio sign-in and the portal open in the bot's own window</span></div>", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    if c1.button("Connect Prep Studio", type="primary", disabled="connect" in ss.pending or not studio_url, width="stretch"):
        run("connect", "connect_studio", studio_url)
    if c2.button("Open the portal", disabled="portal" in ss.pending, width="stretch"):
        run("portal", "open_portal", portal_url)
    if "connect" in ss.pending:
        st.info("Sign in to Google in the bot's browser window if it asks (only the first time).")
    if not studio_url:
        st.warning("Set the Prep Studio web app URL in Settings (sidebar).")

    st.markdown("<div class='card'><span class='step'>2</span><b>In the portal: Start a Dispute, then enter the reference</b><br>"
                "<span class='kv'>Type the Prep Studio reference number in the IDR Cockpit panel on the portal page, or pick it here</span></div>",
                unsafe_allow_html=True)
    if snap.get("studio"):
        if st.button("Refresh the US desk queue") or ss.queue is None:
            try:
                ss.queue = wait("studio_queue")
            except Exception as exc:
                st.error(str(exc))
        rows = ss.queue or []
        if rows:
            df = pd.DataFrame([{"Reference": q.id, "Payer": q.plan, "Kind": q.kind, "Lines": q.lines, "Initiate by": q.initiate_by,
                                "Window": {"early": "Not open yet", "window": "Open", "late": "Late (extension)"}.get(q.band, q.band)}
                               for q in rows])
            st.dataframe(df, hide_index=True, width="stretch")
            pick = st.selectbox("Reference number", [q.id for q in rows])
            if st.button("Use this dispute", disabled="load" in ss.pending):
                run("load", "load_reference", pick)
        else:
            st.caption("No disputes are Ready for US desk.")

# Live status -----------------------------------------------------------------------------------------
with right:
    @st.fragment(run_every=1)
    def live() -> None:
        s = worker.snapshot
        for e in worker.drain_logs():
            if e["level"] != "DEBUG":
                ss.log_lines.append(f"{e['ts'][11:]}  {e['level']:<7} {e['action']}: {e['detail']}")
        st.markdown("<div class='card'><span class='step'>3</span><b>Co-pilot</b> · the bot fills each page you open</div>",
                    unsafe_allow_html=True)
        a, b, c = st.columns(3)
        a.markdown(f"<div class='kv'>Dispute</div><div class='big'>{s.get('dispute') or '—'}</div>", unsafe_allow_html=True)
        b.markdown(f"<div class='kv'>Page on screen</div><div class='big' style='font-size:15px'>{s.get('page_title') or '—'}</div>",
                   unsafe_allow_html=True)
        line = f"{min(s.get('line', 0), s.get('lines', 0))} of {s.get('lines')}" if s.get("lines") else "—"
        c.markdown(f"<div class='kv'>Line item</div><div class='big'>{line}</div>", unsafe_allow_html=True)
        if s.get("dispute"):
            st.caption(f"{s.get('provider', '')} → {s.get('payer', '')} · {s.get('kind', '')} · state: {s.get('state')}")
        if s.get("problems"):
            st.error("Fix in Prep Studio before filing:\n\n" + "\n".join(f"- {p}" for p in s["problems"]))
        elif s.get("message"):
            (st.success if s.get("confirmation") else st.info)(s["message"])
        if s.get("to_check"):
            st.warning("Check these on the portal:\n\n" + "\n".join(f"- {t}" for t in s["to_check"]))
        if s.get("minutes", 0) >= 40:
            st.warning(f"Portal session: {s['minutes']} minutes used. The portal times out at 60 minutes and saves nothing.")
        reports = s.get("reports") or []
        if reports:
            r = reports[-1]
            st.markdown(f"**{r['title']}{' · line ' + str(r['line_no']) if r.get('line_no') else ''}** · {r['at']}")
            st.dataframe(pd.DataFrame([{"Field": f["label"].rstrip(":")[:70], "Prep Studio": f["expected"][:60],
                                        "Portal": f["actual"][:60], "Result": STATUS_STYLE.get(f["status"], (f["status"],))[0]}
                                       for f in r["fields"]]), hide_index=True, width="stretch")
        if s.get("dispute"):
            x, y, z = st.columns(3)
            if x.button("Fill this page again", help="Replaces what is on the page with Prep Studio's values"):
                worker.call("refill")
            if y.button("◀ Line"):
                worker.call("set_line", max(0, s.get("line", 1) - 2))
            if z.button("Line ▶"):
                worker.call("set_line", s.get("line", 1))
        if s.get("confirmation") and ss.get("seen_confirmation") != s["confirmation"]:
            ss.seen_confirmation = s["confirmation"]
            st.rerun(scope="app")

    live()

# Step 4: mark as filed -------------------------------------------------------------------------------
st.markdown("<div class='card'><span class='step'>4</span><b>After you click Submit: mark it as filed in Prep Studio</b><br>"
            "<span class='kv'>Same as the copy desk: portal number, the Notice PDF, and when and how the other party was sent a copy</span></div>",
            unsafe_allow_html=True)
hello = None
try:
    hello = wait("studio_hello", timeout=10) if snap.get("studio") else None
except Exception:
    hello = None
f1, f2 = st.columns([3, 2])
with f1:
    number = st.text_input("Portal dispute number", value=snap.get("confirmation", ""), placeholder="DISP-1234567")
    p1, p2 = st.columns(2)
    if p1.button("Save the portal page as PDF", disabled=not snap.get("portal_open"),
                 help="Use this on the portal's confirmation page (same as Save as PDF)."):
        try:
            ss.pdf = (f"Notice of IDR Initiation - {snap.get('dispute') or 'dispute'}.pdf", wait("capture_pdf", timeout=60))
        except Exception as exc:
            st.error(f"Could not save the page as PDF: {exc}. Use Save as PDF in the portal and upload it instead.")
    upload = p2.file_uploader("…or upload the PDF", type=["pdf"], label_visibility="collapsed")
    if upload is not None:
        ss.pdf = (upload.name, upload.getvalue())
    if ss.pdf:
        st.caption(f"PDF ready: {ss.pdf[0]} ({len(ss.pdf[1]) / 1024:.0f} KB)")
with f2:
    notice_date = st.date_input("Copy of the notice sent to the other party on", value=date.today(), max_value=date.today())
    methods = hello.nip_methods if hello else ["Email", "Mail", "Fax", "Portal"]
    method = st.selectbox("Sent by", ["Select"] + methods)
if st.button("Mark as filed in Prep Studio", type="primary", disabled=not snap.get("dispute")):
    num = number.strip().upper()
    if not CONFIRMATION_PATTERN.fullmatch(num):
        st.error("Enter the portal dispute number, like DISP-1234567.")
    elif not ss.pdf:
        st.error("Save or upload the Notice of IDR Initiation PDF first.")
    elif method == "Select":
        st.error("Pick how the notice was sent to the non-initiating party.")
    else:
        try:
            wait("mark_filed", num, ss.pdf[1], ss.pdf[0], notice_date.isoformat(), method, timeout=180)
            ss.pdf, ss.queue = None, None
            st.success(f"Marked as filed: {num}. The dispute's downloaded documents were deleted from this computer.")
            st.rerun()
        except concurrent.futures.TimeoutError:
            st.error("Prep Studio did not answer in time. Check the dispute in Prep Studio before trying again.")
        except Exception as exc:
            st.error(str(exc))

with st.expander("Activity log"):
    st.code("\n".join(ss.log_lines[-200:]) or "No activity yet.", language="log")
    st.caption(f"Full log: {config.LOG_DIR}")
