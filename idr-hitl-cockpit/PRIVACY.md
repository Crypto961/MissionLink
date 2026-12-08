# IDR Cockpit: where dispute data goes (PHI data flow)

For the compliance officer and IT. This describes what the software does. It is not a HIPAA
certification: compliance also depends on your Business Associate Agreements (BAAs), devices,
accounts and policies (see the checklist at the end).

## Summary

The cockpit adds **no new service** that receives dispute data. Dispute data (PHI) moves only between:

1. **IDR Prep Studio**, your Google Workspace Apps Script web app, where the data already lives
   (Google Sheets and Drive), and
2. **The CMS IDR portal**, where the US desk files it today,

through **this PC**, using your installed **Google Chrome**. Everything else runs on this PC.

## Data flow

| Step | From → to | What | How |
| --- | --- | --- | --- |
| Read a dispute | Prep Studio (Google Workspace) → this PC | Field values and the dispute's portal documents | Chrome, signed in with your Workspace account; Prep Studio checks your US Member / Admin role on every call |
| Fill the form | this PC → the portal website you enter at start | The same values and documents the US desk types and uploads today | Chrome, only on pages of that website, only over https |
| Mark as filed | this PC → Prep Studio | DISP number, the Notice PDF, notice date and method | Same function as the copy desk's Mark as filed |

Nothing else receives dispute data. The cockpit has no database and no API keys, and it does not
call any other website.

## What stays on this PC, and for how long

| What | Where | Kept |
| --- | --- | --- |
| Downloaded dispute documents | `%LOCALAPPDATA%\IDR-Cockpit\data\files\<dispute>\` (not the program folder: a Desktop synced to OneDrive would upload them) | Deleted after Mark as filed, when you change dispute, when the browser closes, and at every cockpit start |
| Values on screen | Memory of the cockpit program and its Chrome tab | Until the cockpit window is closed |
| Activity log | `%LOCALAPPDATA%\IDR-Cockpit\logs\bot-YYYYMMDD.jsonl` | No PHI: field keys, statuses, counts, dispute reference and DISP number only (a test enforces it). Deleted after 90 days (`IDR_LOG_RETENTION_DAYS`) |
| Sign-in cookies | `%LOCALAPPDATA%\IDR-Cockpit\browser_profile\` (the cockpit's own Chrome profile) | Until you delete the folder; keeps Google and portal sign-in |
| Settings | `%LOCALAPPDATA%\IDR-Cockpit\cockpit_settings.json` | Prep Studio URL and similar; no PHI |

## Which website gets the data

At every start the cockpit asks for the portal's address. Any https website is accepted (http is
refused). For that session the bot fills fields, shows its panel and accepts panel commands **only on
pages of the website entered**: not on other tabs, other sites, or sites a page links to. Check the
address before you click Open the portal; the cockpit shows the site name in its header.

## The ledger database

The cockpit reads the IDR portal back end's ledger file on this PC (by default
`C:\idr_portal_db\idr_ledger.db`; if it is elsewhere, the person chooses it once). It is opened
**read-only**: the cockpit cannot change it. Nothing from it is sent anywhere or written to the
activity log. The "Structure report" lists table and column names and row counts only, so it can be
shared for support without sharing data.

## Local only

- The cockpit screen is a local file shown in the bot's Chrome window. There is no web server and no
  open network port, so no other computer (or other program) can open it.
- The screen loads nothing from the internet (its Content Security Policy blocks it). It reaches the
  cockpit program only through a channel attached to that one tab; the portal page cannot use it.
- The panel on the portal page is built inside the page; it loads nothing from outside.

## The bot's Chrome profile

The bot uses your installed Google Chrome with a separate profile folder (`browser_profile/`), so it
never sees your everyday tabs, bookmarks or other accounts. In that profile these Chrome features are
turned off, because they can send typed text or page content to Google:

- Chrome Sync (history, autofill, passwords)
- Enhanced spell check (sends typed text to Google)
- Translate, search suggestions, "make searches and browsing better", navigation error suggestions
- Saving addresses, payment cards and form entries; saving passwords
- Crash reports (they can contain page memory) and the disk cache of pages

Safe Browsing stays on in standard mode (it checks website addresses, not form content). Chrome's
security sandbox stays on, and your organization's Chrome policies apply; the cockpit never works around them.

Why not your everyday Chrome profile: Chrome does not allow automation of the profile you browse with,
and it would give the bot your other tabs and accounts. Sign in to the cockpit profile with the same
Workspace account; your organization's Chrome policies apply to it once you sign in.

## If Microsoft Edge is used instead of Chrome

"Start IDR Cockpit with Edge.bat" runs the cockpit in the installed Microsoft Edge, with its own profile
folder and the same settings turned off as for Chrome. Edge also has Microsoft cloud features that can
receive page content or typed text: **Microsoft Editor** (spelling and grammar), **Copilot / sidebar**,
**shopping**, and **diagnostic data**. The cockpit cannot turn all of these off reliably. Before Edge is
used with real disputes, IT should confirm Edge is approved for PHI (for example under your Microsoft 365
agreement) and turn those features off by policy.

## Not PHI, but leaves the PC (setup only)

- First start downloads Python packages from PyPI (software only).
- The code is kept on GitHub. It holds only synthetic demo data (DEMO claim numbers). Real data folders
  (`data/`, `logs/`, `browser_profile/`, `cockpit_settings.json`) are excluded from git.

## Checklist for compliance

- [ ] Google Workspace BAA signed, and it covers the Google services Prep Studio uses (Sheets, Drive,
      and Apps Script web apps). Ask your Workspace admin.
- [ ] US desk PCs: full-disk encryption (BitLocker), screen lock, current Windows and Chrome updates.
- [ ] Each US desk user signs in with their own Workspace account and their own IDR portal account.
- [ ] Prep Studio Users tab: only the people who need it are US Members or Admins.
- [ ] Never paste real dispute data into email, chat, tickets or AI tools (including AI assistants
      used to build or support this software). Use the Demo mode or synthetic data for support.
- [ ] When a PC is reassigned, delete `%LOCALAPPDATA%\IDR-Cockpit` (profile, sign-in cookies, logs).
- [ ] If IT blocks programs from controlling Chrome, IT decides whether to allow it for the cockpit, or whether
      Edge may be used instead (with Microsoft Editor, Copilot, shopping and diagnostic data off).
