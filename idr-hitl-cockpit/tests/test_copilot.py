"""The co-pilot against the demo portal, with the test acting as the person.

The person clicks Start a Dispute, enters the reference, clicks Next / Save & Add Another, answers the
batching pop-up and (in one test) Submit. The bot only fills. Every value the portal captured is
compared with the Prep Studio plan, and the portal's submit counter must stay 0 unless the person submits.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

import config
import portal_selectors as sel
from bot_engine import ActionLog, BotState, IDRBot, UnsafeClick
from tests.conftest import OPEN_DISPUTES

pytestmark = pytest.mark.browser

# Prep Studio field key -> the demo portal's field name (the bot never sees these; it works by label).
PORTAL_NAME = {
    "q_prior_2022": "prior", "q_acting_as": "acting", "tin": "tin", "npi": "npi", "q_plan_type": "plantype",
    "fehb_enrollment_code": "fehb", "on_start_date": "onstart", "on_evidence": "onevidence", "extension_reason": "extreason",
    "ext_approval": "extfile", "cooling_dispute_ref": "coolref", "cooling_docs": "coolfile", "consent_waiver": "consent",
    "dispute_type": "dtype", "bundled_payment": "bundled", "prov_name": "provname", "prov_group_name": "provgroup",
    "plan_role": "planrole", "plan_name": "planname", "idr_entity": "idre", "third_party_attest": "thirdparty",
    "coi_attest": "coi", "additional_docs": "additional",
    "description": "description", "claim_number": "claim", "service_date": "dos", "qpa": "qpa", "cost_sharing": "cost",
    "initial_payment": "initial", "item_types": "items", "other_desc": "otherdesc", "service_code": "code",
    "modifiers": "mods", "pos_code": "pos", "location": "location", "qpa_docs": "qpadocs",
}


def portal_name(key: str) -> str:
    return PORTAL_NAME.get(key, key)  # prov_email, plan_city, prov_p1_name ... use the same names


@pytest.fixture
def bot(tmp_path):
    b = IDRBot(log=ActionLog(log_dir=tmp_path / "logs"), slow_mo=0, profile_dir=tmp_path / "profile",
               studio_url=config.MOCK_PREP_STUDIO_URL, files_dir=tmp_path / "files")
    b.connect_studio(timeout_ms=15_000)
    b.open_portal(config.MOCK_PORTAL_URL)
    yield b
    b.close()


def portal(bot):
    return bot.portal_page().evaluate("window.__portal")


def person_clicks_next(page, plan, saved_lines: int) -> None:
    """What the person does on each page: answer the pop-up, or click the page's navigation button."""
    if page.locator("#batch-modal").is_visible():
        page.click("#batch-yes")
        return
    pid = page.evaluate("window.__portal.page")
    if pid == "lines":
        last = saved_lines == len(plan.lines) - 1
        page.click("section:visible button[data-nav=%s]" % ("save" if last else "add"))
    else:
        page.locator("section:visible button[data-nav=next]").click()


def drive_to_review(bot, dispute_id: str, max_steps: int = 60):
    page = bot.portal_page()
    page.click("#start-dispute")  # the person
    bot.tick()
    page.evaluate("ref => window.idrCockpit({action: 'reference', value: ref})", dispute_id.lower())  # typed in the panel
    for _ in range(max_steps):
        status = bot.tick()
        P = portal(bot)
        assert not page.locator("section:visible .err").inner_text(), page.locator("section:visible .err").inner_text()
        if P["page"] == "review":
            return status
        person_clicks_next(page, bot.plan, len(P["lines"]))
    raise AssertionError("did not reach Review & Submit")


def expected_value(f):
    if f.type == "file":
        return sorted(d.name for d in f.files)
    if f.type == "check":
        return bool(f.value)
    if f.key == "modifiers":
        return "; ".join(f.value or [])
    if f.type == "checkboxes":
        return list(f.value or [])
    return f.value


def actual_value(v):
    return sorted(v) if isinstance(v, list) and v and str(v[0]).endswith(".pdf") else v


@pytest.mark.parametrize("dispute_id", OPEN_DISPUTES)
def test_fills_every_page_the_person_opens(bot, dispute_id):
    status = drive_to_review(bot, dispute_id)
    plan = bot.plan
    P = portal(bot)
    assert P["submitCount"] == 0, "the bot must never submit"
    assert bot.state is BotState.REVIEW and status["page_id"] == "review"
    assert status["problems"] == []
    for page in plan.pages + [plan.final_page]:
        got = P["values"][page.id]
        for f in page.fields():
            if f.key in sel.NOT_ON_PORTAL or (f.blank and f.type != "check"):
                continue
            assert actual_value(got[portal_name(f.key)]) == expected_value(f), (page.id, f.key)
    assert len(P["lines"]) == len(plan.lines)
    for line, saved in zip(plan.lines, P["lines"]):
        for f in line.fields:
            if f.key in sel.NOT_ON_PORTAL or (f.blank and f.type != "check"):
                continue
            assert actual_value(saved[portal_name(f.key)]) == expected_value(f), (line.line_no, f.key)
    bad = [(r.title, r.line_no, x.key, x.status) for r in bot.reports for x in r.fields if not x.ok]
    assert bad == []
    # The bot never touched a button: every navigation was the person's.
    assert P["nextClicks"] == len(plan.pages) + len(plan.lines) + 1
    actions = [e["action"] for e in bot.log.entries]
    assert "blocked" not in actions


def test_lines_follow_the_person_without_a_saved_table(bot, monkeypatch):
    monkeypatch.setattr(sel, "LINE_SAVED_ROWS", ())
    drive_to_review(bot, "IDR-DEMO-007")
    assert [l["claim"] for l in portal(bot)["lines"]] == [l.get("claim_number").value for l in bot.plan.lines]
    assert [l["qpa"] for l in portal(bot)["lines"]] == [l.get("qpa").value for l in bot.plan.lines]


def test_keeps_what_the_person_typed_and_refills_on_request(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    page.get_by_label("Tax ID:").fill("999999999")  # the person typed something before the bot
    bot.load_reference("IDR-DEMO-005")
    bot.tick()
    tin = next(f for f in bot.reports[-1].fields if f.key == "tin")
    assert tin.status == "differs" and page.get_by_label("Tax ID:").input_value() == "999999999"
    assert any("Tax ID" in t for t in bot.status()["to_check"])
    bot.refill()
    bot.tick()
    assert page.get_by_label("Tax ID:").input_value() == bot.plan.pages[0].fields()[2].value


def test_back_and_next_do_not_duplicate(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    bot.load_reference("IDR-DEMO-005")
    bot.tick()
    page.locator("section:visible button[data-nav=next]").click()
    bot.tick()
    page.locator("section:visible button[data-nav=back]").click()
    bot.tick()
    assert bot.reports[-1].page_id == "qual"
    assert {f.status for f in bot.reports[-1].fields} <= {"already", "blank", "skipped"}


def test_safety_guard_refuses_buttons_and_links(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    for target in ("section:visible button[data-nav=next]", "#submit-dispute", "#batch-yes", "#start-dispute"):
        with pytest.raises(UnsafeClick):
            bot._assert_safe(page.locator(target).first)
    bot._assert_safe(page.get_by_label("Tax ID:"))  # inputs are fine
    bot._assert_safe(page.locator("input[type=radio]").first)
    assert portal(bot)["submitCount"] == 0


def test_waits_for_a_reference_then_fills_the_page_on_screen(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    status = bot.tick()
    assert status["dispute"] == "" and page.get_by_label("Tax ID:").input_value() == ""
    page.evaluate("() => window.idrCockpit({action: 'reference', value: 'IDR-DEMO-999'})")
    status = bot.tick()
    assert "not found" in status["message"].lower() and status["dispute"] == ""
    page.evaluate("() => window.idrCockpit({action: 'reference', value: 'IDR-DEMO-005'})")
    status = bot.tick()
    assert status["dispute"] == "IDR-DEMO-005" and page.get_by_label("Tax ID:").input_value() != ""


def test_not_open_dispute_fills_nothing(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    bot.load_reference("IDR-DEMO-012")
    status = bot.tick()
    assert status["problems"] and page.get_by_label("Tax ID:").input_value() == ""


def test_person_submits_then_marks_filed(bot):
    drive_to_review(bot, "IDR-DEMO-006")
    page = bot.portal_page()
    page.click("#submit-dispute")  # the person
    status = bot.tick()
    assert status["confirmation"].startswith("DISP-") and bot.state is BotState.SUBMITTED_BY_HUMAN
    pdf = bot.capture_pdf()
    assert pdf.startswith(b"%PDF")
    files_dir = bot.files_dir / "IDR-DEMO-006"
    assert files_dir.exists()
    bot.mark_filed(status["confirmation"], pdf, "Notice.pdf", time.strftime("%Y-%m-%d"), "Email")
    assert not files_dir.exists(), "downloaded documents are deleted after filing"
    assert "IDR-DEMO-006" not in [q.id for q in bot.studio_queue()]
    assert bot.plan is None and bot.state is BotState.WAITING_FOR_REFERENCE


def test_logs_hold_no_dispute_values(bot):
    """PHI stays out of the activity log: no claim numbers, amounts, dates, names, addresses or file names."""
    drive_to_review(bot, "IDR-DEMO-009")
    text = bot.log.path.read_text(encoding="utf-8")
    plan = bot.plan
    values = set()
    for f in plan.all_fields():
        if isinstance(f.value, str) and len(f.value) >= 4 and f.type not in ("radio", "select", "check", "checkboxes"):
            values.add(f.value)
        values.update(d.name for d in f.files)
    leaked = sorted(v for v in values if v in text)
    assert leaked == [], leaked


def test_documents_are_removed_when_the_dispute_changes(bot):
    page = bot.portal_page()
    page.click("#start-dispute")
    bot.load_reference("IDR-DEMO-005")
    first = bot.files_dir / "IDR-DEMO-005"
    assert first.exists()
    bot.load_reference("IDR-DEMO-006")
    assert not first.exists() and (bot.files_dir / "IDR-DEMO-006").exists()
    bot.clear()
    assert not (bot.files_dir / "IDR-DEMO-006").exists()


def test_cockpit_profile_privacy_settings(bot):
    import json
    prefs = json.loads((bot.profile_dir / "Default" / "Preferences").read_text(encoding="utf-8"))
    assert prefs["spellcheck"]["use_spelling_service"] is False
    assert prefs["autofill"]["profile_enabled"] is False and prefs["credentials_enable_service"] is False
    assert prefs["translate"]["enabled"] is False and prefs["search"]["suggest_enabled"] is False


def serve_mock_portal_at(context, *hosts):
    """Serve the demo form at fake https sites (no network), to test which sites the bot fills."""
    html = config.MOCK_PORTAL_URL and (config.DEMO_DIR / "mock_idr_portal.html").read_text(encoding="utf-8")
    for host in hosts:
        context.route(f"https://{host}/**", lambda route: route.fulfill(status=200, content_type="text/html", body=html))


def test_fills_only_on_the_site_entered(bot):
    serve_mock_portal_at(bot.context, "portal.example", "other.example")
    portal = bot.open_portal("https://portal.example/disputes")
    assert bot.portal_host == "portal.example"
    other = bot.context.new_page()
    other.goto("https://other.example/disputes")  # a second site with the same form
    other.click("#start-dispute")
    other.evaluate("() => window.idrCockpit({action: 'reference', value: 'IDR-DEMO-005'})")  # refused: not the portal
    bot.tick()
    assert bot.plan is None
    assert bot.portal_page() is portal
    assert other.evaluate("() => !!window.__idrCockpitUpdate") is False  # no panel on other sites
    assert other.get_by_label("Tax ID:").input_value() == ""
    portal.click("#start-dispute")
    bot.tick()
    assert portal.evaluate("() => !!window.__idrCockpitUpdate") is True
    portal.evaluate("() => window.idrCockpit({action: 'reference', value: 'IDR-DEMO-005'})")
    bot.tick()
    assert portal.get_by_label("Tax ID:").input_value() != ""
    assert other.get_by_label("Tax ID:").input_value() == ""


def test_leftover_cockpit_window_is_closed_at_start(tmp_path):
    """A Chrome left open on the cockpit profile by an earlier start used to break every start."""
    import subprocess
    import diagnose
    prof = tmp_path / "profile"
    prof.mkdir()
    exe = config.CHROMIUM_EXECUTABLE or "/opt/google/chrome/chrome"
    orphan = subprocess.Popen([exe, f"--user-data-dir={prof}", "--headless=new", "--no-sandbox", "about:blank"],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    other = subprocess.Popen([exe, f"--user-data-dir={tmp_path / 'someone-elses'}", "--headless=new", "--no-sandbox", "about:blank"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        deadline = time.monotonic() + 15
        while not diagnose.cockpit_browser_pids(prof) and time.monotonic() < deadline:
            time.sleep(0.3)
        assert diagnose.cockpit_browser_pids(prof)
        b = IDRBot(log=ActionLog(log_dir=tmp_path / "logs"), slow_mo=0, profile_dir=prof, files_dir=tmp_path / "files")
        b.start()
        assert b.first_page.evaluate("1 + 1") == 2
        assert any(e["action"] == "closed_leftover" for e in b.log.entries)
        assert other.poll() is None, "Chrome windows on other profiles are never touched"
        b.close()
    finally:
        for p in (orphan, other):
            if p.poll() is None:
                p.kill()
