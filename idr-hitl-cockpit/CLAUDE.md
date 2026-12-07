# IDR HITL Cockpit

Human-in-the-loop RPA for the federal IDR "Notice of IDR Initiation" web form. A Streamlit cockpit
drives a headed Playwright Chromium that fills the form, attaches documents and stops. A person
reviews and clicks Submit.

## Stack
- Python 3.11+, Playwright (sync API, Chromium), Streamlit, pandas + openpyxl, Pydantic v2, pytest.
- No database. The case queue is an `.xlsx` or `.csv` file.

## Commands
- Install: `pip install -r requirements.txt && playwright install chromium`
- Sample queue: `python scripts/make_sample_cases.py` (writes `sample_cases.xlsx` and `sample_docs/`)
- Cockpit: `streamlit run cockpit_app.py`
- Tests: `pytest` (`-m "not browser"` skips the Playwright tests)
- Tests with no display (CI, containers): `IDR_HEADLESS=1 pytest`
- Map real selectors: `playwright codegen --user-data-dir=./browser_profile <portal url>`

## Layout
- `config.py`: every URL, timeout, path and env override. No literals for these anywhere else.
- `models.py`: `IDRCase` (Pydantic) and the column mapping. All case validation lives here.
- `case_queue.py`: load and save the queue (`.xlsx` / `.csv`). Keeps unknown columns.
- `portal_selectors.py`: every DOM selector, as ordered fallback lists. Named so it does not
  shadow the stdlib `selectors` module (asyncio and subprocess import it).
- `bot_engine.py`: `IDRBot` (fills one case) and `BotWorker` (thread that owns Playwright).
- `cockpit_app.py`: Streamlit UI only. No Playwright calls, no validation rules.
- `tests/mock_idr_portal.html`: local multi-section copy of the form. Tests never hit a live portal.

## Hard constraints
1. The bot never submits. No code path may click, press Enter on, or call `.submit()` / `requestSubmit()`
   on the form's final Submit button. `IDRBot._click` refuses any element that matches
   `SUBMIT_BUTTON`. Tests must keep proving the mock form's submit counter stays at 0.
2. After filling, the browser stays open (headed) in state `AWAITING_HUMAN_SUBMIT` until the operator
   records the outcome or closes it.
3. Production runs headed: `headless=False` via `launch_persistent_context` on `./browser_profile`
   (cookies and MFA persist). `IDR_HEADLESS=1` is for tests only.
4. Only portal hosts in `config.ALLOWED_PORTAL_HOSTS` (plus `file://` for the mock) can be opened.
5. Every bot action is logged (UI stream + `logs/` JSON lines). Never log document contents.
6. Playwright objects stay on the `BotWorker` thread. Streamlit talks to it through queues only.
7. Selectors only in `portal_selectors.py`. Code refers to fields by key (`FIELDS["claim_number"]`).
8. Waits use `wait_for_selector` / locator waits with timeouts from `config.py`. No `time.sleep` in
   the engine except the operator wait loop's poll interval.
9. No real patient data (PHI) in the repo: sample cases, fixtures and docs stay synthetic.
   `browser_profile/`, `data/` and `logs/` are git-ignored.
10. A case reaches `Completed` only with a confirmation number entered by a person (`DISP-<digits>`).

## Case fields (spreadsheet columns)
Case_ID, Claim_Number, Provider_NPI, Dispute_Amount, Service_Code, Plan_Type, Supporting_Doc_Path,
Status (Pending, In Review, Completed, Failed), Confirmation_Number.
Plan_Type must be one of the 7 portal options in `models.PLAN_TYPES` (exact text).

## When changing the portal mapping
Record with codegen, paste the new selectors as the first entry of the field's list in
`portal_selectors.py`, keep the old ones as fallbacks, and run `pytest`.
