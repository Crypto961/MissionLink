# IDR Cockpit (US desk co-pilot)

Human-in-the-loop RPA for the federal IDR "Notice of IDR Initiation" web form. The person drives the
portal (sign in, Start a Dispute, Next, Save & Add Another, pop-ups, Submit). After they enter a Prep
Studio reference number in the panel on the portal page, the bot recognizes each page on screen and
fills its empty fields from IDR Prep Studio. It never clicks a button or a link.

## Stack
- Python 3.11+, Playwright sync API driving the installed Google Chrome (own hardened profile), Pydantic v2, pytest.
- UI: `ui/cockpit.html`, a local page in the bot's Chrome window. No web server, no open port, no Streamlit.
- Data sources: IDR Prep Studio (Google Apps Script web app, v4.2+), read through `google.script.run` in
  the bot's own signed-in tab; and the local ledger database (`ledger.py`, read-only). No API keys. Node is only needed to regenerate demo data.

## Commands
- Windows users: double-click `Start IDR Cockpit.bat` (sets up `.venv` on first run, then starts).
- Install by hand: `pip install -r requirements.txt` (uses installed Chrome; `IDR_BROWSER_CHANNEL=chromium` needs `python -m playwright install chromium`)
- Cockpit: `python cockpit.py` (`--demo` starts in Demo mode; Live/Demo switch in the header)
- Tests: `pytest` (headed) · `IDR_HEADLESS=1 pytest` (no display) · `pytest -m "not browser"`
- In a container without Playwright's browser build: `IDR_CHROMIUM_EXECUTABLE=/opt/pw-browsers/chromium`
- Regenerate demo data from the real Prep Studio code: `node tools/prep_studio_sim.js`
- Portable Windows zip (own Python, no install): `python tools/build_portable.py` (the launchers use
  `runtime\python.exe` when present). Never commit the zip.
- Map real portal selectors: `python -m playwright codegen --user-data-dir=./browser_profile <portal url>`

## Layout
- `config.py`: URLs, timeouts, paths. Env var > `cockpit_settings.json` (cockpit Settings) > default.
  Profile, documents, logs and settings live in `STATE_DIR` (`%LOCALAPPDATA%\IDR-Cockpit` on Windows, never
  the program folder, which may be OneDrive-synced).
- `diagnose.py`: explains a failed Chrome start (IT policies such as `RemoteDebuggingAllowed`); `cockpit.py --check`
  and `Check this PC.bat` print the local report.
- `ledger.py`: the IDR portal back end's SQLite ledger (`config.LEDGER_DB_PATH`, default
  `C:\idr_portal_db\idr_ledger.db`; if missing the cockpit asks: Windows file window or pasted path, remembered).
  Opened read-only (`mode=ro`, `query_only`). Its values are never logged; the structure report has names only.
- `models.py`: `FillPlan` (what `botFillPlan` returns) and `plan_problems` (pre-fill checks).
- `prep_studio.py`: `PrepStudio` bridge. Only `config.PREP_STUDIO_FUNCTIONS` may be called.
- `portal_selectors.py`: every portal DOM assumption (page headings, section titles, label aliases,
  overrides, line-item markers, never-click list). Named so it does not shadow stdlib `selectors`.
- `bot_engine.py`: `IDRBot` (co-pilot: `tick()` detects the page and fills it; on-page panel; privacy
  hardening of the Chrome profile).
- `cockpit.py`: `CockpitApp`, the single-thread loop: screen events -> `do_<action>` -> `bot.tick()` -> `render()`.
- `ui/cockpit.html`: the cockpit screen (Prep Studio look). Calls `window.cockpit(action, data)`, a
  binding on that tab only; Python redraws it with `window.render(state)`. Loads nothing external (CSP).
- `demo/`: local Prep Studio (`mock_prep_studio*.html` + generated `prep_studio_demo.*`) and a local
  7-page copy of the form (`mock_idr_portal.html`). Tests and Demo mode use these only.
- `tools/prep_studio_sim.js`: runs Prep Studio's Code.gs + DemoData.gs in Node with in-memory
  Sheets/Drive and writes the demo fixture. Reads `../oon-operating-model/IDR-Prep-Studio-v4-Build/01-Web-App`.
- Prep Studio side: the "IDR Cockpit bot bridge" section of that Code.gs (`botHello`, `botQueue`,
  `botFillPlan`, `botFileChunk`; `markFiled` is the existing copy desk function).

## Hard constraints
1. The person navigates and submits. The bot only types, picks options, ticks boxes and attaches files.
   Every element the bot touches goes through `IDRBot._assert_safe`, which refuses buttons, links,
   submit inputs and anything whose text is a navigation word. Tests prove the demo portal's
   `submitCount` stays 0 and `nextClicks` equals the person's clicks.
2. Fill only what is empty. A value the person typed is never overwritten; it is reported as
   "differs". "Fill this page again" (the person's choice) replaces values.
3. Values come only from Prep Studio's fill plan, in copy desk format (dates `Sep 15, 2026`, money
   `1234.50`, phones `(817) 566-1232`, modifiers `25; 59`). No value is invented or reformatted here.
4. A plan with problems (`plan_problems`), or a dispute not Ready / not open yet, fills nothing.
5. Production runs headed with `launch_persistent_context` on `STATE_DIR/browser_profile` (Google and portal
   sign-in persist), with Chrome's sandbox on (`chromium_sandbox`; off only as root on Linux). `IDR_HEADLESS=1`
   is for tests only. Never work around an IT browser policy on the user's behalf. Edge (`IDR_BROWSER_CHANNEL=msedge`,
   `Start IDR Cockpit with Edge.bat`) is offered only as an IT-approved alternative; Playwright's own Chromium is not offered.
6. The portal is asked at every start (any https site, `check_portal_url`; http refused). The bot fills,
   shows its panel and accepts panel events only on that session's site (`IDRBot.portal_host`,
   `is_portal_url`), never other tabs. Prep Studio only on `script.google.com`; `file://` only for demo pages.
7. PHI stays local or goes only to Prep Studio and the CMS portal (see `PRIVACY.md`). Every bot action
   is logged (UI + `logs/` JSON lines) with field keys, statuses and counts only: never field values,
   file names or document contents (`test_logs_hold_no_dispute_values`). No external assets, no new
   services, no listening port, Chrome profile hardened (`CHROME_PRIVACY_PREFS/ARGS`).
8. One thread owns Playwright (`CockpitApp.run`). Binding callbacks (cockpit screen, portal panel)
   only queue events; `step()` handles them. The portal panel's binding accepts only portal pages; the
   screen's binding exists only on the cockpit tab.
9. Selectors only in `portal_selectors.py`. The bot finds fields by page heading, section title and
   label from the plan; `FIELD_OVERRIDES` (from codegen) wins over labels.
10. No PHI in the repo: demo data is synthetic (DEMO claim numbers). `browser_profile*/`, `data/`
    (downloaded documents: deleted after filing, on dispute change, on close and at start), `logs/`
    and `cockpit_settings.json` are git-ignored.
11. Mark as filed needs a person-confirmed `DISP-<digits>`, the Notice PDF, the notice date and method
    (same rules as Prep Studio's `markFiled`).

## Changing Prep Studio's bot functions
Bump `BOT_API_VERSION` in Code.gs and `config.PREP_STUDIO_API` together, run `node tools/prep_studio_sim.js`,
then `pytest`.

## When the real portal differs
Record with codegen. Add a different heading to `PAGE_TITLE_ALIASES`, a different label to
`LABEL_ALIASES`, or a recorded selector to `FIELD_OVERRIDES` (keyed by Prep Studio field key). Then `pytest`.
