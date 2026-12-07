"""Streamlit cockpit: load the queue, inspect a case, launch the bot, watch the log, record the outcome.

UI only. Validation lives in models.py, file handling in case_queue.py, and every Playwright call
runs on the BotWorker thread (bot_engine.py).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

import config
from bot_engine import BotState, BotWorker
from case_queue import CaseQueue
from models import CONFIRMATION_PATTERN, PLAN_TYPES, CaseStatus

st.set_page_config(page_title="IDR HITL Cockpit", page_icon="🛫", layout="wide")

STATUS_COLORS = {
    CaseStatus.PENDING.value: "background-color: #fef3c7",
    CaseStatus.IN_REVIEW.value: "background-color: #dbeafe",
    CaseStatus.COMPLETED.value: "background-color: #dcfce7",
    CaseStatus.FAILED.value: "background-color: #fee2e2",
}

ss = st.session_state
ss.setdefault("queue", None)
ss.setdefault("worker", None)
ss.setdefault("log_lines", [])
ss.setdefault("notice", None)


# Helpers --------------------------------------------------------------------------------------------
def load_sample() -> None:
    if not config.SAMPLE_CASES_PATH.exists():
        subprocess.run([sys.executable, str(config.BASE_DIR / "scripts" / "make_sample_cases.py")], check=True)
    ss.queue = CaseQueue.load(config.SAMPLE_CASES_PATH)
    ss.notice = f"Loaded {config.SAMPLE_CASES_PATH.name}"


def get_worker(slow_mo: int) -> BotWorker:
    worker: BotWorker | None = ss.worker
    browser_open = worker is not None and worker.bot is not None and worker.bot.is_open
    if worker is not None and worker.is_alive() and (browser_open or worker._bot_kwargs["slow_mo"] == slow_mo):
        return worker
    if worker is not None and worker.is_alive():
        worker.shutdown()
    worker = BotWorker(slow_mo=slow_mo)
    worker.start()
    ss.worker = worker
    return worker


def status_style(row: pd.Series) -> list[str]:
    return [STATUS_COLORS.get(str(row.get("Status") or CaseStatus.PENDING.value), "")] * len(row)


def save_queue(queue: CaseQueue) -> None:
    path = queue.save()
    ss.notice = f"Saved {path.name}"


# Sidebar --------------------------------------------------------------------------------------------
with st.sidebar:
    st.header("Case queue")
    upload = st.file_uploader("Upload cases (.xlsx or .csv)", type=["xlsx", "csv"])
    if upload is not None and ss.get("upload_name") != upload.name:
        try:
            ss.queue = CaseQueue.from_upload(upload.getvalue(), upload.name, config.DATA_DIR / Path(upload.name).stem)
            ss.upload_name = upload.name
            ss.notice = f"Loaded {upload.name} (working copy saved to data/)"
        except Exception as exc:  # show the problem, keep the old queue
            st.error(f"Could not read {upload.name}: {exc}")
    st.button("Load sample_cases.xlsx", on_click=load_sample, width="stretch")

    st.header("Browser")
    target = st.radio("Target", ["Live portal", "Mock form (local test)"], index=0,
                      help=f"Live portal: {config.PORTAL_URL}")
    portal_url = config.PORTAL_URL if target == "Live portal" else config.MOCK_PORTAL_URL + "?loginDelay=1500"
    slow_mo = st.slider("slow_mo (ms between actions)", 0, 1000, config.SLOW_MO_MS, step=50,
                        help="Takes effect the next time the browser opens.")
    if ss.worker is not None and ss.worker.bot is not None and ss.worker.bot.is_open:
        if st.button("Close browser", width="stretch"):
            ss.worker.close_browser()
    st.caption(f"Profile: `{config.BROWSER_PROFILE_DIR}`\n\nSign-in wait: {config.LOGIN_TIMEOUT_MS // 60000} min")
    if ss.queue is not None and ss.queue.path is not None:
        st.download_button("Download queue", ss.queue.to_bytes(), file_name=ss.queue.path.name,
                           width="stretch")

# Main -----------------------------------------------------------------------------------------------
st.title("IDR HITL Cockpit")
st.caption("The bot fills the Notice of IDR Initiation and stops. **You** review and click Submit in the browser.")
if ss.notice:
    st.toast(ss.notice)
    ss.notice = None

queue: CaseQueue | None = ss.queue
if queue is None:
    st.info("Upload a case file in the sidebar, or click **Load sample_cases.xlsx**.")
    st.stop()

rows = queue.rows()
counts = pd.Series([r.status for r in rows]).value_counts()
m = st.columns(5)
m[0].metric("Cases", len(rows))
for col, status in zip(m[1:], CaseStatus):
    col.metric(status.value, int(counts.get(status.value, 0)))
if dupes := queue.duplicate_ids():
    st.warning("Duplicate Case_ID values: " + ", ".join(dupes))

table = queue.frame.copy()
table.insert(0, "Valid", ["✅" if r.case else f"❌ {len(r.errors)}" for r in rows])
st.dataframe(table.style.apply(status_style, axis=1), width="stretch", hide_index=True)

ids = [r.case_id for r in rows if r.case_id]
if not ids:
    st.error("No rows have a Case_ID.")
    st.stop()
pending_first = sorted(ids, key=lambda i: queue.find(i).status == CaseStatus.COMPLETED.value)
case_id = st.selectbox("Case", pending_first)
row = queue.find(case_id)

left, right = st.columns([1, 1])
with left:
    st.subheader(f"Inspector · {case_id}")
    if row.case:
        c = row.case
        st.success("All fields valid")
        st.table(pd.DataFrame(
            [("Claim_Number", c.claim_number), ("Provider_NPI", c.provider_npi),
             ("Dispute_Amount", f"${c.dispute_amount:,.2f}"), ("Service_Code", c.service_code),
             ("Plan_Type", c.plan_type), ("Supporting_Doc_Path", str(c.supporting_doc_path)),
             ("Status", c.status.value), ("Confirmation_Number", c.confirmation_number or "")],
            columns=["Field", "Value"]).set_index("Field"))
    else:
        st.error(f"{len(row.errors)} problem(s). Fix the spreadsheet and reload.")
        for e in row.errors:
            st.markdown(f"- {e}")
        with st.expander("Valid Plan_Type values"):
            st.markdown("\n".join(f"- {p}" for p in PLAN_TYPES))

    worker: BotWorker | None = ss.worker
    busy = worker is not None and (worker.busy.is_set() or worker.state in (
        BotState.LAUNCHING, BotState.WAITING_FOR_LOGIN, BotState.FILLING))
    can_launch = row.case is not None and row.case.ready_to_launch and not busy
    if st.button("🚀 Launch bot (fill only, no submit)", type="primary", disabled=not can_launch):
        worker = get_worker(slow_mo)
        try:
            worker.fill(row.case, portal_url)
            queue.set_status(case_id, CaseStatus.IN_REVIEW)
            save_queue(queue)
            ss.log_lines.append(f"--- launch {case_id} -> {portal_url}")
        except Exception as exc:
            st.error(str(exc))
        st.rerun()
    if row.case and not row.case.ready_to_launch:
        st.caption("This case is Completed.")

with right:
    @st.fragment(run_every=1)
    def live_panel() -> None:
        worker: BotWorker | None = ss.worker
        for e in worker.drain_logs() if worker else []:
            if e["level"] != "DEBUG":
                ss.log_lines.append(f"{e['ts'][11:]} {e['level']:<7} {e['action']}: {e['detail']}")
        ss.log_lines = ss.log_lines[-400:]
        state = worker.state if worker else BotState.IDLE
        st.subheader("Execution log")
        st.markdown(f"**Bot state:** {state.value}" + (f" · case {worker.current_case_id}" if worker and
                                                        worker.current_case_id else ""))
        if state is BotState.WAITING_FOR_LOGIN:
            st.warning("Sign in and finish MFA in the browser window. The bot continues on its own.")
        if state is BotState.AWAITING_HUMAN_SUBMIT:
            st.warning("Form filled. Review every field in the browser, then click **Submit** yourself.")
        st.code("\n".join(ss.log_lines[-60:]) or "No activity yet.", language="log")
        result = worker.last_result if worker else None
        if result and result.fields:
            st.dataframe(pd.DataFrame([{"Field": f.label, "Expected": f.expected, "In form": f.actual,
                                        "OK": "✅" if f.ok else "❌"} for f in result.fields]),
                         hide_index=True, width="stretch")
        if result and result.error:
            st.error(result.error)
        if worker and worker.detected_confirmation and worker.detected_confirmation != ss.get("suggested"):
            ss.suggested = worker.detected_confirmation
            st.rerun(scope="app")

    live_panel()

st.divider()
st.subheader("Record the outcome (after you submit in the browser)")
with st.form("outcome", clear_on_submit=False):
    suggestion = ss.get("suggested") or ""
    number = st.text_input("Confirmation number from the portal", value=suggestion, placeholder="DISP-1234567",
                           help="Shown by the portal after you click Submit. Check it before saving.")
    a, b = st.columns(2)
    complete = a.form_submit_button("✅ Mark Completed and save", type="primary")
    failed = b.form_submit_button("Mark Failed")
if complete:
    number = number.strip().upper()
    if not CONFIRMATION_PATTERN.fullmatch(number):
        st.error("Enter the portal confirmation number, e.g. DISP-1234567.")
    else:
        try:
            queue.set_status(case_id, CaseStatus.COMPLETED, number)
            save_queue(queue)
            ss.suggested = None
            st.rerun()
        except Exception as exc:
            st.error(str(exc))
if failed:
    queue.set_status(case_id, CaseStatus.FAILED)
    save_queue(queue)
    st.rerun()
