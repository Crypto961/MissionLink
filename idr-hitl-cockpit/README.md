# IDR HITL Cockpit

Fills the federal **Notice of IDR Initiation** form from a spreadsheet and stops before Submit.
A person reviews the filled form in the open Chromium window and clicks Submit themselves.

## Run it
```bash
cd idr-hitl-cockpit
pip install -r requirements.txt
playwright install chromium
python scripts/make_sample_cases.py     # sample_cases.xlsx + sample_docs/ (synthetic)
streamlit run cockpit_app.py            # opens http://localhost:8501
```
In the sidebar: **Load sample_cases.xlsx** (or upload your own), choose **Mock form** to try it
safely or **Live portal**, pick a case, check the inspector, then **Launch bot**. Sign in and do MFA
in the browser when asked (the bot waits up to 5 minutes). When the log says
*paused_for_human*, review the form, click Submit in the browser, then enter the DISP number in
the cockpit and click **Mark Completed and save**.

## Map the real portal selectors
```bash
playwright codegen --user-data-dir=./browser_profile --target python -o recorded.py https://nsa-idr.cms.gov/
```
Sign in, open the Notice of IDR Initiation form, and click into each field once (Health Plan Type,
NPI, Claim Number, Service Code, QPA, the file upload, each Continue button). **Do not click Submit
while recording.** Copy each recorded selector (`get_by_label("Claim Number")` becomes
`internal:label="Claim Number"` or a CSS selector) to the top of the matching list in
`portal_selectors.py`, keep the old entries as fallbacks, and run `pytest`.

## Tests
```bash
pytest                    # headed; needs a display
IDR_HEADLESS=1 pytest     # no display (CI, containers)
pytest -m "not browser"   # skip the Playwright tests
```

## Settings (environment variables)
`IDR_PORTAL_URL`, `IDR_ALLOWED_HOSTS`, `IDR_SLOW_MO_MS`, `IDR_LOGIN_TIMEOUT_MS`,
`IDR_BROWSER_PROFILE`, `IDR_CHROMIUM_EXECUTABLE` (use a specific Chromium build), `IDR_HEADLESS`
(tests only). See `config.py`.
