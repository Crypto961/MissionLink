"""The ledger database: found or asked for, opened read-only, never logged."""
from __future__ import annotations

import sqlite3

import pytest

import config
from ledger import Ledger, LedgerError, open_configured
from tests.conftest import make_ledger


def test_opens_read_only(tmp_path):
    led = Ledger(config.LEDGER_DB_PATH)
    assert [t.name for t in led.tables()] == ["disputes", "line_items", "ready"]
    assert {t.name: t.rows for t in led.tables()} == {"disputes": 2, "line_items": 0, "ready": 1}
    with pytest.raises(sqlite3.OperationalError):
        led.conn.execute("UPDATE disputes SET status = 'x'")
    with pytest.raises(sqlite3.OperationalError):
        led.conn.execute("CREATE TABLE t (x)")
    led.close()
    check = sqlite3.connect(config.LEDGER_DB_PATH)
    assert check.execute("SELECT status FROM disputes ORDER BY id").fetchall() == [("Ready",), ("Filed",)]


def test_structure_report_has_names_not_values():
    led = Ledger(config.LEDGER_DB_PATH)
    report = led.structure_report()
    assert "TABLE disputes  (2 rows)" in report and "claim_number" in report and "VIEW ready" in report
    for value in ("IDR-DEMO-005", "DEMOCLAIM0001", "1218.92", "Ready'"):
        assert value not in report


def test_missing_file_is_not_created(tmp_path, monkeypatch):
    missing = tmp_path / "nowhere" / "idr_ledger.db"
    monkeypatch.setattr(config, "LEDGER_DB_PATH", missing)
    led, why = open_configured()
    assert led is None and "No file" in why and not missing.exists()


def test_other_files_are_refused(tmp_path):
    text = tmp_path / "notes.db"
    text.write_text("not a database")
    with pytest.raises(LedgerError, match="not a SQLite"):
        Ledger(text)
    with pytest.raises(LedgerError, match="folder"):
        Ledger(tmp_path)


def test_path_with_spaces_and_hash(tmp_path):
    odd = tmp_path / "IDR portal #1"
    odd.mkdir()
    led = Ledger(make_ledger(odd / "idr ledger.db"))
    assert len(led.tables()) == 3


@pytest.mark.browser
def test_cockpit_asks_for_the_ledger_when_missing(tmp_path, monkeypatch):
    from cockpit import CockpitApp
    from tests.test_cockpit import step
    monkeypatch.setattr(config, "LEDGER_DB_PATH", tmp_path / "missing" / "idr_ledger.db")
    monkeypatch.setattr(config, "STATE_DIR", tmp_path)  # the structure report is written here
    app = CockpitApp(profile_dir=tmp_path / "profile", slow_mo=0, files_dir=tmp_path / "files", log_dir=tmp_path / "logs")
    app.start()
    try:
        ui = app.page
        step(app)
        assert ui.locator("#ask-ledger").is_visible() and ui.locator("#ask").is_hidden()
        assert "not found" in ui.inner_text("#ledger-why")
        ui.fill("#ledger-path", str(tmp_path / "wrong.txt"))
        ui.click("#ledger-use")
        step(app)
        assert "No file" in ui.inner_text("#banner") and ui.locator("#ask-ledger").is_visible()
        good = make_ledger(tmp_path / "elsewhere.db")
        ui.fill("#ledger-path", f'"{good}"')  # pasted with quotes, as Windows "Copy as path" does
        ui.click("#ledger-use")
        step(app)
        assert ui.locator("#ask-ledger").is_hidden() and ui.locator("#ask").is_visible()  # then the portal question
        assert "Connected, read-only" in ui.inner_text("#ledger-status")
        assert "disputes (2)" in ui.inner_text("#ledger-tables")
        assert config._saved()["IDR_LEDGER_DB"] == str(good)  # remembered
        ui.click("#ask-demo")
        step(app)
        ui.click("#m-live")
        step(app)
        ui.fill("#ask-url", "https://portal.example/")
        ui.evaluate("document.getElementById('ask').classList.add('hide')")
        ui.click("#ledger-report")
        step(app)
        report = (config.STATE_DIR / "ledger-structure.txt").read_text()
        assert "TABLE disputes" in report and "DEMOCLAIM0001" not in report
        log = app.log.path.read_text()
        assert "DEMOCLAIM0001" not in log and "IDR-DEMO-005" not in log
    finally:
        app.bot.close()


@pytest.mark.browser
def test_cockpit_skip_and_change(tmp_path, monkeypatch):
    from cockpit import CockpitApp
    from tests.test_cockpit import step
    monkeypatch.setattr(config, "LEDGER_DB_PATH", tmp_path / "missing.db")
    app = CockpitApp(profile_dir=tmp_path / "profile", slow_mo=0, files_dir=tmp_path / "files", log_dir=tmp_path / "logs")
    app.start()
    try:
        ui = app.page
        ui.click("#ledger-skip")
        step(app)
        assert ui.locator("#ask-ledger").is_hidden() and "Not connected" in ui.inner_text("#ledger-status")
        ui.click("#ask-demo")
        step(app)
        ui.click("#m-live")
        step(app)
        ui.evaluate("document.getElementById('ask').classList.add('hide')")
        ui.click("#ledger-change")
        step(app)
        assert ui.locator("#ask-ledger").is_visible()
    finally:
        app.bot.close()
