"""The cockpit screen (ui/cockpit.html) end to end, in Demo mode, with the test as the person.

The person clicks the cockpit's buttons, drives the demo portal, submits, and marks the dispute as
filed. The screen talks to Python only through its own tab's binding.
"""
from __future__ import annotations

import pytest

from cockpit import CockpitApp

pytestmark = pytest.mark.browser


@pytest.fixture
def app(tmp_path):
    a = CockpitApp(demo=False, profile_dir=tmp_path / "profile", slow_mo=0, files_dir=tmp_path / "files", log_dir=tmp_path / "logs")
    a.start()
    yield a
    a.bot.close()


def step(app, n: int = 1) -> None:
    for _ in range(n):
        app.page.wait_for_timeout(100)  # delivers the screen's clicks
        app.step()


def test_full_dispute_through_the_cockpit_screen(app):
    ui = app.page
    ui.click("#ask-demo")
    step(app)
    assert ui.locator("#demo-pill").is_visible()
    ui.click("#connect")
    step(app, 2)
    assert "US Member" in ui.inner_text("#who")
    assert ui.locator("#queue button[data-use]").count() == 6
    assert ui.locator("#queue button[data-use='IDR-DEMO-012']").is_disabled()  # not open yet
    ui.click("#portal")
    step(app, 2)
    portal = app.bot.portal_page()
    portal.click("#start-dispute")
    ui.click("#queue button[data-use='IDR-DEMO-005']")
    step(app, 2)
    assert ui.inner_text("#k-dispute") == "IDR-DEMO-005"
    assert ui.inner_text("#k-page") == "Introduction & Qualification Questions"
    assert ui.locator("#report .s-filled").count() >= 6
    for _ in range(12):
        P = portal.evaluate("window.__portal")
        if P["page"] == "review":
            break
        if P["page"] == "lines":
            portal.click("section:visible button[data-nav=save]")
        else:
            portal.locator("section:visible button[data-nav=next]").click()
        step(app, 2)
    assert portal.evaluate("window.__portal.submitCount") == 0
    portal.click("#submit-dispute")  # the person
    step(app, 2)
    assert ui.input_value("#number").startswith("DISP-")
    ui.click("#filed")  # no PDF yet: refused
    step(app)
    assert "PDF" in ui.inner_text("#banner")
    ui.click("#capture")
    step(app)
    assert "PDF ready" in ui.inner_text("#pdf-info")
    ui.select_option("#method", "Email")
    ui.click("#filed")
    step(app, 2)
    assert "marked as filed" in ui.inner_text("#banner")
    assert ui.locator("#queue button[data-use='IDR-DEMO-005']").count() == 0
    assert not (app.bot.files_dir / "IDR-DEMO-005").exists()


def test_screen_binding_is_only_on_the_cockpit_tab(app):
    ui = app.page
    ui.click("#ask-demo")
    step(app)
    ui.click("#portal")
    step(app, 2)
    portal = app.bot.portal_page()
    assert portal.evaluate("typeof window.cockpit") == "undefined"
    assert ui.evaluate("typeof window.cockpit") == "function"


def test_settings_refuse_other_sites(app):
    ui = app.page
    ui.click("#ask-demo")
    step(app)
    ui.evaluate("document.getElementById('settings').open = true")
    ui.fill("#studio-url", "https://evil.example/macros/s/x/exec")
    ui.click("#save-settings")
    step(app)
    assert "not a Prep Studio web app URL" in ui.inner_text("#banner")


def test_uploaded_file_must_be_a_pdf(app, tmp_path):
    bad = tmp_path / "notice.pdf"
    bad.write_text("not a pdf")
    app.page.set_input_files("#upload", str(bad))
    step(app, 2)
    assert "not a PDF" in app.page.inner_text("#banner")
    assert app.pdf is None


def test_asks_for_the_portal_at_launch(app):
    from tests.test_copilot import serve_mock_portal_at
    ui = app.page
    assert ui.locator("#ask").is_visible()  # Live mode: the first question
    ui.fill("#ask-url", "http://portal.example/disputes")
    ui.click("#ask-go")
    step(app)
    assert "https" in ui.inner_text("#banner") and ui.locator("#ask").is_visible()
    serve_mock_portal_at(app.bot.context, "portal.example")
    ui.fill("#ask-url", "portal.example/disputes")  # https:// is added
    ui.click("#ask-go")
    step(app, 2)
    assert ui.locator("#ask").is_hidden()
    assert "portal.example" in ui.inner_text("#portal-site")
    assert app.bot.portal_page() is not None
    import config
    assert config._saved().get("IDR_PORTAL_URL") == "https://portal.example/disputes"  # offered next time
    ui.click("#change-portal")
    step(app)
    assert ui.locator("#ask").is_visible() and ui.input_value("#ask-url") == "https://portal.example/disputes"


def test_demo_button_skips_the_question(app):
    app.page.click("#ask-demo")
    step(app)
    assert app.page.locator("#ask").is_hidden() and app.page.locator("#demo-pill").is_visible()
