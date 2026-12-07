"""Fill plan parsing and pre-launch checks (no browser)."""
import pytest

import config
from models import FillPlan, Hello, QueueItem, plan_problems
from prep_studio import StudioNotAllowed, check_studio_url, safe_name
from bot_engine import PortalNotAllowed, check_portal_url, is_portal_url


def test_fixture_comes_from_prep_studio(demo):
    assert demo["generatedBy"] == "tools/prep_studio_sim.js"
    Hello.model_validate(demo["hello"])
    assert {QueueItem.model_validate(q).id for q in demo["queue"]} == set(demo["plans"])


def test_every_kind_is_covered(demo, plan_of):
    kinds = {plan_of(d).kind for d in demo["plans"]}
    assert kinds == {"Single Line Item – Not Bundled", "Single Line Item – Bundled", "Batched Items or Services"}
    assert any(len(plan_of(d).lines) >= 12 for d in demo["plans"])


def test_open_disputes_have_no_problems(demo, plan_of):
    for d, p in demo["plans"].items():
        problems = plan_problems(plan_of(d))
        assert (problems == []) == (not p["notOpen"]), (d, problems)


def test_not_open_dispute_is_blocked(plan_of):
    assert any("Not open yet" in x for x in plan_problems(plan_of("IDR-DEMO-012")))


@pytest.mark.parametrize("key,value,message", [
    ("npi", "12345", "10 digits"), ("tin", "12-345", "9 digits"), ("on_start_date", "10/19/2026", "Sep 15, 2026"),
])
def test_bad_header_values_are_caught(demo, key, value, message):
    raw = demo["plans"]["IDR-DEMO-007"]
    plan = FillPlan.model_validate(raw)
    field = next(f for f in plan.all_fields() if f.key == key)
    field.value = value
    assert any(message in p for p in plan_problems(plan))


def test_bad_line_values_are_caught(plan_of):
    plan = plan_of("IDR-DEMO-007")
    plan.lines[1].get("claim_number").value = "DEMO 7060"
    plan.lines[1].get("qpa").value = "$1,218.92"
    plan.lines[1].get("modifiers").value = ["25", "59", "XU", "76", "LT"]
    problems = plan_problems(plan)
    assert any(p.startswith("Line 2: Claim Number") for p in problems)
    assert any(p.startswith("Line 2: Qualifying Payment Amount") for p in problems)
    assert any("Modifiers" in p for p in problems)


def test_missing_documents_are_caught(plan_of, tmp_path):
    plan = plan_of("IDR-DEMO-005")
    assert any("not downloaded" in p for p in plan_problems(plan, {}))


def test_filed_dispute_is_not_fillable(demo):
    raw = dict(demo["plans"]["IDR-DEMO-005"], status="Filed")
    assert any("Ready for US desk" in p for p in plan_problems(FillPlan.model_validate(raw)))


def test_urls():
    check_studio_url("https://script.google.com/macros/s/AKfy123/exec")
    check_studio_url(config.MOCK_PREP_STUDIO_URL)
    for bad in ("https://evil.example/macros/s/x/exec", "http://script.google.com/macros/s/x/exec", "https://script.google.com/home"):
        with pytest.raises(StudioNotAllowed):
            check_studio_url(bad)
    # Any https website is accepted; the bot fills only on the one entered for the session.
    assert check_portal_url("https://nsa-idr.cms.gov/paymentdisputes/s/") == "nsa-idr.cms.gov"
    assert check_portal_url("https://idr-gateway.example.org/start") == "idr-gateway.example.org"
    for bad in ("http://nsa-idr.cms.gov/", "javascript:alert(1)", "ftp://x.example/", "https://localhost/", "nsa-idr.cms.gov",
                "file:///C:/Users/me/secret.html"):
        with pytest.raises(PortalNotAllowed):
            check_portal_url(bad)
    assert is_portal_url("https://nsa-idr.cms.gov/a", "nsa-idr.cms.gov")
    assert is_portal_url("https://login.nsa-idr.cms.gov/a", "nsa-idr.cms.gov")
    assert not is_portal_url("https://nsa-idr.cms.gov.evil.example/", "nsa-idr.cms.gov")
    assert not is_portal_url("http://nsa-idr.cms.gov/a", "nsa-idr.cms.gov")
    assert not is_portal_url("https://other.example/", "nsa-idr.cms.gov")
    assert not is_portal_url("https://nsa-idr.cms.gov/a", None)
    assert is_portal_url(config.MOCK_PORTAL_URL, None) and not is_portal_url(config.MOCK_PREP_STUDIO_URL, None)


def test_safe_name():
    assert safe_name('EOB: "a/b".pdf') == "EOB_ _a_b_.pdf"
    assert safe_name("..") == "document"
