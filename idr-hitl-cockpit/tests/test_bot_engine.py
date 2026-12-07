"""Runs the real bot against tests/mock_idr_portal.html in Chromium.

Proves: every field is filled from sample_cases.xlsx, the document is attached, the bot pauses at
review in AWAITING_HUMAN_SUBMIT, and the form's submit counter stays at 0.
"""
from __future__ import annotations

import time

import pytest

import config
import portal_selectors as sel
from bot_engine import (ActionLog, BotState, BotWorker, IDRBot, LoginTimeout, PortalNotAllowed,
                        SelectorNotFound, SubmitGuardError, check_portal_url)
from case_queue import CaseQueue

pytestmark = pytest.mark.browser

DOM_IDS = {"plan_type": "healthPlanType", "provider_npi": "providerNpi", "claim_number": "claimNumber",
           "service_code": "serviceCode", "dispute_amount": "qpaAmount"}


@pytest.fixture(scope="module")
def cases(sample_xlsx):
    rows = CaseQueue.load(sample_xlsx).rows()
    assert all(r.case for r in rows)
    return [r.case for r in rows]


@pytest.fixture(scope="module")
def bot(tmp_path_factory):
    b = IDRBot(log=ActionLog(log_dir=tmp_path_factory.mktemp("logs")), slow_mo=0,
               profile_dir=tmp_path_factory.mktemp("profile"))
    b.start()
    yield b
    b.close()


def submit_count(bot) -> int:
    return bot.page.evaluate("window.__submitCount")


@pytest.mark.parametrize("index", [0, 1, 2])
def test_fills_every_field_and_pauses_before_submit(bot, cases, mock_url, index):
    case = cases[index]
    bot.log.entries.clear()
    bot.open_portal(mock_url(300))
    bot.wait_for_login()
    result = bot.fill_case(case)

    assert result.error is None
    assert result.state is BotState.AWAITING_HUMAN_SUBMIT
    assert bot.state is BotState.AWAITING_HUMAN_SUBMIT
    assert result.all_verified, [f for f in result.fields if not f.ok]

    page = bot.page
    expected = case.portal_values()
    for key, dom_id in DOM_IDS.items():
        el = page.locator(f"#{dom_id}")
        actual = (el.evaluate("e => e.options[e.selectedIndex].text") if key == "plan_type"
                  else el.input_value())
        assert actual == expected[key], key
    files = page.locator("#supportingDocs").evaluate("e => Array.from(e.files).map(f => f.name)")
    assert files == [case.supporting_doc_path.name]

    # Paused on the review page with the summary built by the form, Submit visible and not clicked.
    assert page.locator("section#review").is_visible()
    assert page.locator("#submit-dispute").is_visible()
    assert page.locator("[data-summary='Claim Number']").inner_text() == case.claim_number
    assert submit_count(bot) == 0
    assert page.locator("#confirmation").is_hidden()
    assert bot.check_operator() == (BotState.AWAITING_HUMAN_SUBMIT, None)

    actions = [e["action"] for e in bot.log.entries]
    assert actions.count("fill") == 5 and "attach" in actions and "paused_for_human" in actions
    assert "submit_blocked" not in actions


def test_submit_guard_refuses_every_submit_selector(bot, cases, mock_url):
    bot.open_portal(mock_url(0))
    bot.wait_for_login()
    bot.fill_case(cases[0])
    with pytest.raises(SubmitGuardError):
        bot._click(sel.SUBMIT_BUTTON, "final submit")
    # The same button reached through a selector that is not in SUBMIT_BUTTON is refused too.
    with pytest.raises(SubmitGuardError):
        bot._click(("section#review button:last-of-type",), "last review button")
    with pytest.raises(SubmitGuardError):
        bot._click(("role=button[name='Submit']",), "submit by role")
    # A plain button labelled Submit is refused even without type=submit.
    bot.page.evaluate("document.getElementById('submit-dispute').type = 'button'")
    with pytest.raises(SubmitGuardError):
        bot._click(("section#review button:last-of-type",), "relabelled submit")
    assert submit_count(bot) == 0
    assert any(e["action"] == "submit_blocked" for e in bot.log.entries)


def test_detects_human_submit(bot, cases, mock_url):
    bot.open_portal(mock_url(0))
    bot.wait_for_login()
    bot.fill_case(cases[1])
    bot.page.locator("#submit-dispute").click()  # the operator, not the bot
    assert submit_count(bot) == 1
    assert bot.check_operator() == (BotState.SUBMITTED_BY_HUMAN, "DISP-1234567")


def test_waits_for_slow_login(bot, mock_url):
    bot.open_portal(mock_url(2500))  # slower than every selector probe: simulates MFA
    start = time.monotonic()
    bot.wait_for_login(timeout_ms=15_000)
    assert time.monotonic() - start >= 2.0


def test_login_timeout(bot, mock_url):
    bot.open_portal(mock_url(-1))  # never signs in on its own
    with pytest.raises(LoginTimeout):
        bot.wait_for_login(timeout_ms=1000)


def test_fallback_selector_used_when_primary_missing(bot, cases, mock_url, monkeypatch):
    spec = sel.FIELDS["claim_number"]
    monkeypatch.setitem(sel.FIELDS, "claim_number",
                        sel.FieldSpec(spec.section, spec.kind, ("#renamedByPortal",) + spec.selectors[1:], spec.label))
    monkeypatch.setattr(config, "SELECTOR_PROBE_MS", 300)
    bot.open_portal(mock_url(0))
    bot.wait_for_login()
    result = bot.fill_case(cases[0])
    claim = next(f for f in result.fields if f.key == "claim_number")
    assert claim.ok and claim.selector == "input[name='claimNumber']"
    assert result.state is BotState.AWAITING_HUMAN_SUBMIT


def test_missing_selector_stops_and_logs(bot, cases, mock_url, monkeypatch):
    spec = sel.FIELDS["service_code"]
    monkeypatch.setitem(sel.FIELDS, "service_code",
                        sel.FieldSpec(spec.section, spec.kind, ("#nope", "#also-nope"), spec.label))
    bot.open_portal(mock_url(0))
    bot.wait_for_login()
    result = bot.fill_case(cases[0])
    assert result.state is BotState.ERROR and "Service Code" in result.error
    assert any(e["action"] == "selector_not_found" for e in bot.log.entries)
    assert submit_count(bot) == 0


def test_only_allowed_portals():
    check_portal_url("https://nsa-idr.cms.gov/paymentdisputes/s/")
    check_portal_url(config.MOCK_PORTAL_URL)
    for url in ("http://nsa-idr.cms.gov/", "https://nsa-idr.cms.gov.evil.example/", "https://example.com/"):
        with pytest.raises(PortalNotAllowed):
            check_portal_url(url)


def test_worker_thread_end_to_end(cases, mock_url, tmp_path):
    worker = BotWorker(slow_mo=0, profile_dir=tmp_path / "profile")
    worker.start()
    try:
        worker.fill(cases[2], mock_url(300))
        deadline = time.monotonic() + 60
        while worker.state is not BotState.AWAITING_HUMAN_SUBMIT and time.monotonic() < deadline:
            assert worker.state is not BotState.ERROR, worker.drain_logs()
            time.sleep(0.2)
        assert worker.state is BotState.AWAITING_HUMAN_SUBMIT
        assert worker.last_result.all_verified
        logs = worker.drain_logs()
        assert {"navigate", "wait_for_login", "form_ready", "fill", "attach", "paused_for_human"} <= {
            e["action"] for e in logs}
        assert all(e["case_id"] == "IDR-DEMO-003" for e in logs if e["action"] == "fill")
        time.sleep(config.OPERATOR_POLL_MS / 1000 * 2)  # the watch loop must not change anything
        assert worker.state is BotState.AWAITING_HUMAN_SUBMIT
    finally:
        worker.shutdown()
        worker.join(timeout=30)
    assert worker.state is BotState.CLOSED
