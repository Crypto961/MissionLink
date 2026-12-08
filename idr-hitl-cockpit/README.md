# IDR Cockpit: the US desk co-pilot

You file the Notice of IDR Initiation in the CMS portal yourself. The IDR Cockpit fills it in for
you, page by page, from the dispute already prepared in **IDR Prep Studio**.

- **You** sign in, click **Start a Dispute**, click **Next**, **Save & Add Another**, answer pop-ups and click **Submit**.
- **The bot** watches the portal page on screen, recognizes it, and fills that page's empty fields and
  documents. It never clicks a button or a link, and it never changes something you typed.

**Privacy:** dispute data goes only between Prep Studio (your Google Workspace), this PC and the
CMS portal, using your installed Google Chrome. See [PRIVACY.md](PRIVACY.md) for the full data flow
and the compliance checklist.

## Start it (Windows)

**Portable package (recommended): no Python needed.** `IDR-Cockpit-Portable.zip` carries its own Python
(the official Windows build, signed by the Python Software Foundation) and its packages in the
`runtime` folder. Nothing is installed on the PC and no administrator rights are needed. Unzip it to
a local folder and double-click **Start IDR Cockpit.bat**. To update, delete the folder and unzip the new one.

**Regular package:** the same files without `runtime`. It needs Python 3.11 or newer and sets itself up on first start:

1. Unzip the folder anywhere (for example your Desktop).
2. Double-click **Start IDR Cockpit.bat**.
   - The first time it sets itself up (a few minutes). Later it starts in seconds.
   - If it says Python is missing, install Python 3.12 from python.org (tick **Add python.exe to PATH**), then double-click again.
   - It needs Google Chrome installed. The bot uses Chrome with its own cockpit profile (your everyday tabs and accounts stay separate).
3. The cockpit opens in its own Chrome window. Keep the black window open; closing the cockpit's Chrome window stops it.

First time only: open **Settings** (step 1 on the cockpit page), paste the **Prep Studio web app URL**
(the address you use for Prep Studio, ending in `/exec`) and click **Save settings**.

## The ledger database

At start the cockpit connects to the ledger file `C:\idr_portal_db\idr_ledger.db` (read-only: it
never changes it). If the file is not there, it asks **Where is the ledger database?**: click
**Choose the file…** (the Windows file window) or paste the full path, then **Use this file**. The
choice is remembered. Under **Connect** you can see the ledger's tables, **Change file**, or save a
**Structure report** (names only, no data) to send for support.

## File a dispute

1. In the cockpit, click **Connect Prep Studio**. Prep Studio opens in the next tab.
   Sign in with your work Google account the first time. You must be a **US Member** or **Admin** in Prep Studio.
2. At start the cockpit asks **Which website do you file on?** Paste the portal address (it remembers the last one)
   and click **Open the portal**. It opens in another tab of the same window. Sign in to the IDR portal, then click **Start a Dispute**.
3. A small **IDR Cockpit** panel sits at the bottom right of the portal page. Type the Prep Studio
   reference number (for example `IDR-261207-AB12`) and click **Start**. You can also pick it from the
   US desk queue in the cockpit and click **Use this dispute**.
4. The bot fills the page on screen. The panel and the cockpit say what was filled and what to check.
   Check the page, then click **Next** yourself. Every new page is filled as it opens.
5. **Line items:** the bot fills line 1. Check it and click **Save & Add Another**; the bot fills line 2,
   and so on. On the last line click **Save Item & Continue**. Use **◀ Line / Line ▶** in the panel if you need another line.
6. **Batched disputes:** after Dispute Type, answer **Yes** on the batching pop-up yourself.
7. On **Review & Submit** the Submit button is outlined in orange. Check every section and click **Submit** yourself.
8. In the cockpit (step 4 on the page): the portal dispute number is filled in from the confirmation page.
   Click **Save the portal page as PDF** (or upload the PDF you saved), enter when and how you sent the
   other party a copy of the notice, and click **Mark as filed in Prep Studio**.
   The dispute moves to Filed in Prep Studio, and its documents are deleted from this computer.

If you typed something yourself, the bot leaves it and lists it under **Check these**. Click
**Fill this page again** to replace the page with Prep Studio's values.

The portal times out after 60 minutes and saves nothing; the cockpit warns you from 40 minutes.

## If Chrome opens on a blank page

Chrome opened, but your PC does not let the cockpit control it. On work PCs this is almost always a
policy set by IT (for example **RemoteDebuggingAllowed** in the Google Admin console). After 45
seconds the cockpit says so in the black window.

1. Double-click **Check this PC.bat**. It tests **Chrome and Edge**, lists the policies IT set for each,
   and opens the report in Notepad. It contains no dispute data and nothing is sent anywhere.
2. If the report says the cockpit can work in **Microsoft Edge**, and IT confirms Edge is approved for
   this work, double-click **Start IDR Cockpit with Edge.bat**. Everything else works the same.
3. Otherwise send the report to IT and ask them to allow the IDR Cockpit for the US desk users, or to say
   which browser to use. Do not work around the policy on your own: it is IT's security decision.

Other causes the report also shows: a browser not installed, or another cockpit window already open
(the cockpit closes its own leftover windows at start).

## Try it without Prep Studio or the portal

Click **Demo** in the cockpit's header (or start it with `python cockpit.py --demo`). A local copy of Prep Studio (6 synthetic disputes)
and a local copy of the 7-page form open instead. Nothing leaves your PC. Steps 1 to 8 are the same.

## Map the real portal (one time, with IT or the team lead)

The bot finds fields by the page heading, section title and label, using Prep Studio's wording (which
follows the CMS user guide). If a field shows **Not found: fill by hand** on the real portal:

```bat
cd path\to\idr-hitl-cockpit
.venv\Scripts\python -m playwright codegen --user-data-dir=./browser_profile --target python -o recorded.py https://nsa-idr.cms.gov/
```

Close the cockpit first (both use the same browser profile). Sign in, click **Start a Dispute**, and
click into each field that was not found. **Do not click Submit while recording.** Then in
`portal_selectors.py`, add the recorded selector under `FIELD_OVERRIDES` with the Prep Studio field
key (for example `"claim_number": ("#claimNumber",)`), or the portal's wording under `LABEL_ALIASES`.

## Prep Studio side

The cockpit needs **Prep Studio v4.2** (the "IDR Cockpit bot bridge" functions in Code.gs). See the
Prep Studio README, section *IDR Cockpit (bot bridge)*.

## For developers

```bash
pip install -r requirements.txt     # uses installed Chrome
pytest                      # headed (needs a display)
IDR_HEADLESS=1 pytest       # no display
node tools/prep_studio_sim.js   # regenerate demo data by running Prep Studio's own Code.gs
```

Settings (environment variable or `cockpit_settings.json`): `IDR_PREP_STUDIO_URL`, `IDR_PORTAL_URL`,
`IDR_SLOW_MO_MS`, `IDR_LOGIN_TIMEOUT_MS`, `IDR_BROWSER_CHANNEL` (auto, chrome,
msedge, chromium), `IDR_BROWSER_PROFILE`, `IDR_CHROMIUM_EXECUTABLE`, `IDR_HEADLESS` (tests only).
