# IDR Initiation Prep Studio (v4.1)

An internal Google Apps Script web app. Lebanon prepares each Notice of IDR Initiation here, on 7 pages that follow the federal **IDR Gateway** web form page by page. The US desk then copies every field into the portal from top to bottom, with one click per field.

Nothing in this app connects to, or sends anything to, the CMS portal.

v3 follows the official **IDR Gateway Notice of IDR Initiation User Guide, version 15.0 (October 14, 2026)**. It also builds in three fixed business facts:
- **We always initiate.** The Studio only prepares initiations by a provider or facility. Plan-side questions and air ambulance options are not built.
- **We are always a health care provider or a health care facility.** "I am (or I am acting on behalf of) a" has only these two options. It comes from the billing entity.
- **The location of service is always Texas.** It is fixed to `TX` on every line, and is still copied to the portal. Our contact state defaults to TX.

The app learns as it is used. Every dropdown list lives in the **Options** tab and grows as people save. The values used most are suggested first, and the defaults follow what recent disputes used. See [The learning system](#the-learning-system).

**New in v4: configuration and access live in the Sheet.**
- **Options:** every list, including the portal's fixed answers. Each option has a stable **Key**, so an admin can reword the text when CMS changes it.
- **Fields:** each field's label, help, required, default, default mode, locked, visible and order.
- **Users:** who may use the app, and their role.
- **BillingEntities:** our billing entities.
- **Admin screens:** an admin edits all of this in the app: Lists, Users, Billing entities, and Settings & fields.
- **Upload before saving:** files can be attached before a dispute or line is saved.
- **RCM Specialist:** Owner is renamed RCM Specialist.

**New in v4.1:**
- **Step gating:** Continue only moves on when the page has nothing left to fix (see [Moving around](#page-order-same-as-the-portal)).
- **Access requests:** people without access can request it, and an Admin approves or rejects the request in **Admin → Users** (see [Access requests](#access-requests)).
- **Lists:** an admin can add, remove and create lists in **Admin → Lists**.
- **Billing entities:** all 24 have a full confirmed profile from the business.

The values written in `Code.gs` are only the fallback seed, used when a tab, list or row is missing.

| File | What it is |
| --- | --- |
| `Code.gs` | Server code: built-in field schema and fallback lists, the Fields merge, roles, Sheet storage, Drive uploads and staging, the portal's rules, deadlines, the learning system, Insights, the admin functions, confirmation PDF, US desk actions, `setup()` and the upgrades |
| `Index.html` | The app: dispute list, the 7 entry pages, the US copy desk, Insights and the Admin screens |
| `Pdf.html` | Layout of the confirmation PDF |
| `DemoData.gs` | Optional. Synthetic demo disputes, view switching for demos, and cleanup |

## IDR Gateway transition: dates for the US desk

- **From November 13, 2026**, the Notice of IDR Initiation web form is inside the IDR Gateway. You sign in, then choose **Disputes → Start a Dispute**.
- For a limited time, the form still works without signing in. **After January 15, 2027** it is only available inside the IDR Gateway.
- **Every US desk user needs an IDR Gateway account joined to our organization** before January 15, 2027. Joined users can also see our disputes under **Disputes → View All Disputes**.
- If you used the portal before, clear the browser cache or use a private window so the updated form loads.
- The copy desk shows a banner with these dates until January 15, 2027.

## Page order (same as the portal)

| Page | Studio page | What it holds |
| --- | --- | --- |
| 1 | Introduction & Qualification Questions | Billing entity (internal box, fills the rest), prior to 1/1/2022, I am a(n), Tax ID and NPI, Health Plan Type, FEHB enrollment code, open negotiation start date with the timing helper, evidence upload, extension reason and its evidence, consent to waive |
| 2 | Dispute Type | A single dispute (then: bundled payment arrangement? Yes or No) or a batched dispute (then: "I reviewed the batching questions and this dispute qualifies") |
| 3 | Initiating party contact | Health care provider name (billing entity), Hospital, Health Care Facility or Group Name, email, phone, fax, mailing address, city, state, ZIP; points of contact (collapsed) |
| 4 | Non-initiating party contact | Insurance provider type (from the plan type), Health Insurance Plan or Company (payer address book), email, phone, fax, address; points of contact (collapsed) |
| 5 | Dispute Line Items | The portal's summary table as a grid, with Edit, Duplicate, Delete, Add line item, and Paste lines from a spreadsheet |
| 6 | Preferred Certified IDR Entity & Conflict of Interest | IDRE legal business name, the third-party question, the conflict of interest attestation, additional documents; initiating party and date shown as filled by the portal |
| 7 | Review & Submit | Every page with its status and an Edit link, the summary table, warnings, and **Save & create confirmation PDF** (sends it to the US desk, also before the filing window opens) |

Then the **US desk** copies it into the portal and marks it filed.

**Moving around.** The stepper at the top shows each page with a ✓ or the number of things to fix. The footer stays at the bottom of the screen with Back, Save and Save & Continue. **Enter** moves to the next field and **Ctrl+S** saves the page (or the open line). Save keeps your work even when something is still missing; Save & Continue checks the page first.

**Step gating.** You cannot move forward past a page that still has something to fix:
- **Save & Continue**, **Ctrl+Enter** and a later page in the stepper all stop on the first page with a blocking issue or a missing required field. The list of problems shows and the first one gets the focus.
- The stepper moves forward only up to that page. **Back** and earlier pages are always allowed, and **Save** keeps a draft with gaps.
- **Line items (page 5):** Continue is blocked while the line form has unsaved changes ("Save or discard the line you are editing", with **Save line** and **Discard**). It is also blocked while a saved line has a problem, or while the line count does not fit the dispute type.
- Notices (for example "the filing window opens on …") never block.
- The server still checks everything when you send a dispute to the US desk.

**Locked chips.** Values that the app sets show as a grey chip, not an input:
- Location of Service: `TX` (fixed).
- I am a(n): from the billing entity, once a saved dispute has confirmed it. **Change** unlocks it.
- Insurance provider type: from the Health Plan Type. **Change** unlocks it.
- Initiating party and date on page 6: the portal fills them.

## The portal's rules in the Studio

### Qualification (page 1)
- **Prior to 1/1/2022 = Yes** or **consent to waive = Yes**: "Not eligible for federal IDR". The dispute cannot go to the US desk.
- **Tax ID or NPI**: at least one is required, not both. Tax ID is 9 digits, NPI is 10 digits.
- **Health Plan Type** is a strict list of the portal's 7 options, in the portal's order: Individual health insurance issuer; Fully-insured ERISA group health plan; Federal Employees Health Benefits (FEHB) carrier; Either partially or fully self-insured ERISA group health plan; Church plan; Non-federal governmental plan (e.g., state or local government plan); No Plan/Issuer Response. New values are not learned, but use counts still set the default (seeded: "Either partially or fully self-insured ERISA group health plan"). A note under it says that Medicare, Medicaid, CHIP, TRICARE or health care sharing ministry coverage is not eligible.
- **FEHB carrier**: the 3-digit enrollment code shows and is required.
- **Open negotiation timing.** The portal counts business days with the open negotiation start date itself as **business day 1** (weekends and the Holiday list are skipped; a start date that is not a business day does not count). Let b be the business days from the start date to today:
  - **b < 31: not open yet (prepare ahead).** Lebanon can finish the dispute and send it to the US desk. The helper and the dispute show a notice, "Filing window opens <date>", that does not block. The portal refuses a filing before day 31 ("...the 30-business-day open negotiation period must elapse before starting the Federal IDR process."), so the US desk cannot start portal entry or mark it filed until the window opens.
  - **31 to 34: initiation window.** The helper shows "Initiation window: first day to last day (n business days left)".
  - **b > 34: extension reason required.** Pick one of the portal's two reasons:
    - "I received an extension approval from the Federal IDR mailbox..." → upload the extension approval.
    - "The item(s) or service(s) under dispute was subject to the cooling off period." → enter the dispute reference number (`DISP-` and digits) and upload the payment determination(s).
    - Without a reason, the dispute is blocked with "Deadline passed".
  - Example: a start of Sep 1, 2026 ends open negotiation on Oct 14; the window is Oct 15 to Oct 20, 2026. A start of Sep 2 gives Oct 16 to Oct 21. Real filings on those days were accepted by the portal.
- **Evidence.** At least one file. In a batch with different open negotiation start dates, enter the first claim's date and upload a notice for each start date.

### Dispute type (page 2) and line items (page 5)
The answer on page 2 sets the line-item layout the portal uses:

| Page 2 answer | Layout | Line rules |
| --- | --- | --- |
| A single dispute, not bundled | Single Line Item – Not Bundled | Exactly 1 line. No Add line item. |
| A single dispute, bundled | Single Line Item – Bundled | Line 1 is the "Bundled Item or Service" (the disputed code). Lines 2 and on are "Component Item or Service" (optional). The grid shows the Line Item Type. |
| A batched dispute | Batched Items or Services | At least 2 lines ("Batched items or services require two or more line items."). At most 50 when the open negotiation started on or after Nov 1, 2026 (the portal's message). The Studio caps every dispute at 50. All dates of service within 30 business days of each other, unless the cooling off extension applies. |

If you change the dispute type after entering lines, the portal asks for the lines again: check page 5.

**Each line item:**
- Description, claim number, date of service, QPA, cost sharing (required) and initial payment (optional).
- **Claim number**: up to 40 letters and digits, no spaces or symbols.
- **Date of service** must be **before** the open negotiation start date.
- Item type: checkboxes, default Emergency item(s)/service(s); "Other" needs a description. Air ambulance is not offered.
- **Service code**: exactly 5 letters or digits.
- **Modifiers**: up to 4 codes of 2 letters or digits. They are stored and copied as the portal shows them: `25; 59`.
- **Place of service**: 2 digits, default 23.
- **Location**: fixed TX.
- QPA documentation: at least one file per line. "Use for all lines with this claim number" links one upload to every line of the claim.
- **Complex State attestation.** If the location is on the `ComplexStates` setting (empty by default), a required tick box shows: "I have reviewed the state-specific eligibility criteria regarding the IDR processes for this item or service, and attest that this item or service is eligible for the Federal IDR process."

**Duplicate lines.** The portal refuses a line with the same claim number, date of service, service code and modifier(s) as a line in an earlier dispute. There are two exceptions: the earlier dispute was closed as ineligible because of the cooling off period, or this dispute has an approved extension.
- The Studio blocks a line that repeats a line of a dispute that is **Ready for US desk** or **Filed**. Draft and Returned disputes do not count.
- The block is lifted only when this dispute has an extension reason. A warning then reminds you to check that the exception really applies.
- A repeat inside the same dispute is always blocked.

Improperly batched or bundled resubmissions use the portal's separate **"Notice of IDR Initiation – Resubmission"** form. That form is out of scope for the Studio, and the duplicate check does not apply to it.

**Paste lines from a spreadsheet** (batched and bundled disputes):
- Copy rows from Excel or Sheets in this order: description, claim number, date of service, QPA, cost sharing, initial payment, service code, modifiers, POS.
- **Check rows** validates each row. **Add** saves them all at once, and only when every row is fine.
- Dates can be `MM/DD/YYYY` or `YYYY-MM-DD`.
- Item type takes the default and location is TX. A blank description is taken from the service code list.

**Files.** Each file must be under 45 MB (an Apps Script limit). The whole dispute must stay under 500 MB (the portal's limit), counting the files the US desk uploads to the portal.

### Contact pages (3 and 4)
- Initiating party: provider name, **Hospital, Health Care Facility or Group Name (now required)**, email, phone, mailing address, city, state, ZIP. Fax is optional.
- Non-initiating party: the **insurance provider type** is set from the plan type: Individual health insurance issuer → Individual health insurance issuer; FEHB carrier → Federal Employee Health Benefits (FEHB) carrier; all others → Group health plan. You can change it.
- **Points of contact** start collapsed. Once a contact name is entered, the full contact is required, including the mailing address.
- **Characters the portal accepts.** The portal checks these when a field loses focus, and so does the Studio:
  - **Names** (provider, group, plan or company, points of contact, signature): letters (accented too), digits, spaces and `, - ’ ' . & ~`.
  - **Addresses and cities**: the same, plus `# / \ :`.
  - Anything else shows an error with a **Fix** button that removes the rejected characters. For example, "GEHA (Government Employees Health Association, Inc.)" becomes "GEHA Government Employees Health Association, Inc.".
  - The Lists screen flags seeded or learned names the portal would reject.

### Page 6
- IDRE legal business name (default: the most used).
- The third-party question (default No): "Is the undersigned individual below a third-party administrator or other service provider initiating on behalf of the plan, issuer, carrier, or Health Care Provider/Health Care Facility/Provider of Air Ambulance Services?"
- The conflict of interest attestation (required tick).
- Additional documents.
- The portal fills the initiating party and the date itself.

## US desk steps

1. Open a dispute under **Ready for US desk**. It opens in the copy desk. Disputes prepared ahead are listed apart under **Not open yet**, with the date their filing window opens. For those, **Start portal entry** and **Mark as filed** stay locked until that date (the server refuses the filing too). You can still review them or return them.
2. Read the **IDR Gateway** banner. Sign in to the IDR Gateway (from Nov 13, 2026), then choose **Disputes → Start a Dispute**.
3. The portal form must be **finished in one session**. It times out after 60 minutes of inactivity and saves nothing when you leave it. Start only when you can finish this dispute in one sitting. Click **Start portal entry** to start the 60-minute timer; it warns you at 50 minutes.
4. Copy each value, top to bottom. The sections follow the portal's pages:
   - **Pages 1 to 4.** Radio and checkbox answers show as "Select" or "Tick" instructions.
   - **Line items**, one tab per line, in the order of the portal's summary table: Description, Claim Number (Line Item Type for bundled disputes), Date, QPA, Location, Service Code, Modifier(s), POS. Cost sharing, initial payment, item types and the QPA documents follow. Use **Save & Add Another** between lines in the portal.
   - **Page 6** and the attestations, then **Review & Submit** in the portal.
5. Download the documents from the dispute folder and upload them where the copy desk says **Upload in portal**.
6. In the portal, select **Submit**. On the confirmation page, select **Save as PDF**.
7. **Send the non-initiating party a copy of the Notice of IDR Initiation the same day.** This is required.
8. **Mark as filed**:
   - The portal dispute number (`DISP-` and digits).
   - The Notice of IDR Initiation PDF.
   - The date and method (Email, Mail, Fax or Portal) you sent the notice to the non-initiating party.

   If that date is not the filing day, the dispute and Insights show a warning.
9. **Optional, later:** record the certified IDR entity finally selected and its status (Pending, Accepted preferred, Alternate accepted, Alternate denied). If the non-initiating party picks another entity, the portal lets you accept or deny it. This tracking never blocks anything.
10. **Something wrong?** Pick a reason, say what to fix, and click **Return to Lebanon**.

Copied formats:
- Dates as `Sep 15, 2026`.
- Amounts as `154.00`.
- Phones as `(817) 566-1232`.
- Modifiers as `25; 59`.

## Roles

Everyone who uses the app must be an **active row on the Users tab**. Anyone else sees the access page (see [Access requests](#access-requests)). Every server function checks the role, not only the screens.

| Role | Can |
| --- | --- |
| **LB Member** | Create disputes; edit Draft and Returned disputes, their lines and files; send them to the US desk; read every dispute and Insights. Cannot file, return or change configuration. |
| **US Member** | Read Ready and Filed disputes; copy desk; Start portal entry; Mark as filed; return to Lebanon; record the IDR entity selection. Cannot edit dispute data or configuration. |
| **Admin** | Everything above (Ready disputes open in the copy desk, with **Open in editor**), plus the **Admin** screens: Lists, Users, Billing entities, Settings & fields. Only admins can run `setup`, the demo functions and `installTriggers`. |

**Users tab rules:**
- Members are never deleted: set **Active** to No.
- The last active Admin cannot be deactivated or given another role.
- Every change is written to the **Log**.
- While the tab has no active member, the account the app runs as is treated as Admin, so nobody is locked out before `setup`.
- There is always at least one active Admin: a change that would leave none (including adding a non-Admin as the first member) is refused.
- First setup: while no member is active, only the script owner (the account the script runs as) can run `setup`, `installTriggers` and the demo functions; other visitors are refused.

## Access requests

Someone who is not an active member sees: "You don't have access to the IDR Prep Studio. If you need access, request it from an Admin." They get a form:
- **Email:** their Google account, filled in and read-only.
- **Full name** and **Team name** (required; the portal's name characters).
- **Notes** (optional, up to 500 characters).

After sending, the page shows "Request sent. An Admin will review it." On a later visit it shows that the request is pending, and they can update it.
- A visitor who is not signed in to a Google account (empty email) sees "Sign in with your organization Google account" instead of the form.
- `requestAccess` is the only server function a non-member can call. It refuses active members and an empty email.
- Each email has at most one Pending request: sending again updates it.
- Requests go to the **AccessRequests** tab: Email, Name, Team, Notes, RequestedAt, Status (Pending, Approved, Rejected), Role, DecidedBy, DecidedAt, DecisionNote.
- When `NotifyAdminsOnRequest` is Yes, every active Admin gets an email about a new request. A failed email is logged and never blocks the request.

**Admin → Users → Requests** lists the requests, Pending first.
- **Approve:** pick the role; the team is filled in from the request. It adds the Users row, or reactivates an existing one.
- **Reject:** with an optional note. A rejected person can request again; the page shows the note.
- Both are written to the **Log**. When `NotifyRequester` is Yes, the person gets an email with the decision.
- The last-admin rule still applies.

## The tabs (v4)

| Tab | Columns |
| --- | --- |
| **Options** | List, Key, Value, Label, Data, Count, LastUsed, Source, Status, Sort, Strict, AddedBy, AddedAt. **Key:** a stable id the rules use (blank for ordinary values). **Sort:** display order (lists with Sort values keep it; others are ranked by use). **Strict = Yes:** the portal's exact wording; the list never learns new values. |
| **Fields** | Page, Section, Order, Key, Label, Help, Type, List, Required, Default, DefaultMode, Locked, Visible, Pattern, PatternMessage, CopyOrder, Notes |
| **Users** | Email, Name, Role (Admin, LB Member, US Member), Team, Active, AddedBy, AddedAt, Notes |
| **AccessRequests** (v4.1) | Email, Name, Team, Notes, RequestedAt, Status, Role, DecidedBy, DecidedAt, DecisionNote |
| **BillingEntities** | Name, ActingAs, TIN, NPI, GroupName, Addr1, Addr2, City, State, ZIP, Email, Phone, Fax, Confirmed, Status, Count, LastUsed, AddedBy, AddedAt, Notes, Aliases (semicolon list) |
| **Settings** | Key, Value, Note (see [Settings](#settings)) |
| **Disputes, LineItems, Files, Log** | As in v3. Disputes: `Owner` is now `RcmSpecialist`. Files: new `LineKey` and `SameClaim` columns, for files attached to a line before it is saved. |

**Strict lists** hold the portal's exact text:
- HealthPlanType, PlanRole, ActingAs, ExtensionReason, ItemType, DisputeType, LineType.
- The fixed answer lists: YesNo, BundledPayment, NipMethod, IdreStatus.

The rules refer to their Keys. For example, HealthPlanType `fehb` asks for the enrollment code; ExtensionReason `cooling` asks for the DISP reference. If CMS rewords an option, an admin edits its Value in **Admin → Lists**. The rules keep working, and disputes saved with the old text keep it.

**Fields tab merge.** At runtime the built-in schema is merged with the Fields tab.
- **The sheet wins** for Label, Help, Required, Default, DefaultMode, Locked, Visible, Order, Pattern, PatternMessage and CopyOrder.
- **Required = Rule** marks fields whose required-ness is portal logic in code: Tax ID or NPI, fields that depend on other answers, and points of contact. These cannot be changed there. The other portal rules stay in code too: timing bands, batch counts, date-of-service spread, duplicate lines and character sets.
- **DefaultMode:**
  - **Fixed** always uses the Default column.
  - **Learned** uses the value most recent saves used, when it dominates (otherwise the Default).
  - **None** gives no default.
- **Tokens in Default:**
  - `@top` = the most used value of the list.
  - `@me` = the signed-in LB Member's email (RCM Specialist).
  - `@myteam` = the signed-in user's team from the Users tab.
- **Locked = Yes** with a Fixed default shows the value as a chip and always stores it (Location of Service = TX).
- **Bad configuration never breaks the app.** Unknown keys, invalid values, a default that is not an option of its list, an invalid pattern, or hiding a required field are all ignored. The built-in value is used instead, and the problem shows as a warning in **Admin → Settings & fields**.
- `setup` adds a Fields row for each new built-in field and never changes existing rows. A built-in label that changes in a later code version therefore does not replace the label already in the sheet.

## Admin screens

- **Lists:** every Options list. You can:
  - **Add** a value to any list, strict lists included (Value, Label, Key, Sort).
  - Reword a value, and change its Key, label or sort order.
  - Hide or activate a value.
  - **Remove** a value: its Options row is deleted, after a confirm. A value used on saved disputes or line items can still be removed: the confirm and a warning show how many use it, and they keep the text.
  - Merge a learned value into another one.
  - **New list:** a name (letters and digits) and its first value. A custom list with no active value left can be deleted (**Delete this list**).

  Some Keys are used by the app's rules: YesNo `yes`, BundledPayment `yes`, HealthPlanType `individual` and `fehb`, PlanRole `group`, `individual` and `fehb`, DisputeType `single` and `batched`, ExtensionReason `approval` and `cooling`, ItemType `emergency` and `other`, LineType `bundled` and `component`, IdreStatus `pending`. A value carrying one of them cannot be removed, hidden or given another Key unless another active value of the list carries the same Key ("used by the rules" shows under it). A strict list always keeps at least one active value. Built-in lists cannot be deleted. Every change is logged and clears the caches.

  Portal options with a Key are reworded, never merged. Names the portal would reject are flagged, with what Fix would give.
- **Users:** add a member (email checked), change the name, role, team, active flag or notes. The **Requests** section handles access requests (see [Access requests](#access-requests)).
- **Billing entities:** add and edit every column, with checks: TIN 9 digits, NPI 10, ZIP, phone, email, the portal's name and address characters, I am a(n) from the ActingAs list.
  - Hide or activate an entity.
  - Renaming keeps the old name in Aliases.
  - Saving a dispute counts uses, adds a new entity (Confirmed No; Hidden while `LearningMode` is Off) and fills empty columns. It never overwrites a non-empty value, except an unconfirmed I am a(n), which the saved dispute confirms.
- **Settings & fields:** edit each setting and each field (label, help, required, default, default mode, locked, visible, order). Values are checked before saving; for example, a default must be an option of its list. Configuration warnings show at the top.

## RCM Specialist and Team

- **RCM Specialist** (was Owner): a searchable box.
  - It suggests active members (by email or name) and the RcmSpecialist list.
  - When nothing matches, it offers **Add new: <typed text>**. A new value must be a valid email; it joins the RcmSpecialist list on save and shows for everyone.
  - For an LB Member it defaults to their own email.
- **Team:** the same searchable box. Any name made of the portal's name characters can be added. It defaults to the signed-in user's team from the Users tab.
- A value the portal would refuse is saved on the draft but never added to a list: a non-email RCM Specialist, a 4-character service code, a 3-character modifier, or a name with rejected characters.

## Upload before saving

- Files can be attached on any page of a new dispute before its first save, and on a new line before the line is saved.
- **New dispute:** the browser gives it a draft token (`DRAFT-…`). Its files wait in the Drive folder **IDR Prep Studio - Disputes/Staging/<token>**. The first save moves them into the dispute's folder and links them to the new dispute id.
- **New line:** the line has a line key. Its files are linked to its line number when the line is saved. "Use for all lines with this claim number" then also attaches them to the claim's other lines.
- Removing a file works the same before and after saving.
- **Draft ownership.** Staged files belong to the member who uploaded them: only they can attach more to, remove from, or (on the first save) relink that draft. An upload that finishes just after the first save still goes to the new dispute.
- A file goes to a saved line by its line number, or to a line not saved yet by its line key; a line number that is not a saved line of the dispute is refused (by uploads and by line saves).
- **Cleanup.** Staged files that never became part of a saved dispute or line are deleted after `StagingDays` days (7 by default). `cleanupStaging_` runs on every `setup`. Run **installTriggers** once from the editor to run it every day at about 3 AM (function `dailyMaintenance`); running it again keeps a single trigger.

## Deploy (about 15 minutes)

1. Create a Google Sheet named **IDR Prep Studio**.
2. In the Sheet, open **Extensions → Apps Script**.
3. Replace the default `Code.gs` with this `Code.gs`.
4. Add two HTML files with **+ → HTML**, named exactly **Index** and **Pdf**, and paste in `Index.html` and `Pdf.html`.
5. Click **Services +**, choose **Google Sheets API** and click **Add**. Keep the identifier `Sheets`. This makes the app much faster; without it the app still works, more slowly.
6. Select **setup** in the function menu and click **Run**. Approve the permissions prompt (it includes sending email, for access request notices). This creates:
   - The tabs **Disputes**, **LineItems**, **Files**, **Options**, **Settings**, **Fields**, **Users**, **BillingEntities**, **AccessRequests** and **Log**.
   - The seed lists in **Options** and **BillingEntities** (see [Seed lists](#seed-lists)).
   - One **Fields** row per field, and the **Settings** rows.
   - A Drive folder named **IDR Prep Studio - Disputes**.
   - You as the first Admin on the **Users** tab.
7. Optional: run **installTriggers** for the daily cleanup of staged uploads.
8. Open the web app (next step) and go to **Admin → Users**. Add every LB Member and US Member, with their team.
9. Each December, add next year's federal holidays to the **Holiday** list (Value `YYYY-MM-DD`). The timing rules use them.
10. **Deploy → New deployment → Web app**. Set **Execute as: Me** and **Who has access: Anyone within your organization**.
11. Share the web app URL with the team.

## IDR Cockpit (bot bridge, v4.2)

The IDR Cockpit is a desktop co-pilot for the US desk. The US Member drives the portal (sign in,
Start a Dispute, Next, Submit); the cockpit fills each portal page from this app's data, in the
same order and format as the copy desk. Nothing in Prep Studio connects to the portal: the cockpit
opens this web app in its own browser window, signed in with the US Member's Google account, and
calls these server functions with `google.script.run`, like this page does:

| Function | Role | What it does |
| --- | --- | --- |
| `botHello()` | US Member, Admin | Who is signed in, the NipMethod list, session minutes |
| `botQueue(filter)` | US Member, Admin | The US desk list (default Ready for US desk), with deadlines |
| `botFillPlan(id)` | US Member, Admin | The dispute as a fill plan: the copy desk pages, sections, shown fields and copy values; every line in copy order; the documents per field |
| `botFileChunk(id, fileId, offset)` | US Member, Admin | A 4 MB piece of a portal document of that dispute (only the five portal upload categories) |
| `markFiled(...)` | US Member, Admin | Unchanged: the cockpit calls it after the person submitted, with the DISP number, the Notice PDF and the notice date and method |

- Only disputes that are Ready for US desk (or Filed) are returned. LB Members are refused.
- Values are the copy desk values: dates `Sep 15, 2026`, amounts `154.00`, phones `(817) 566-1232`,
  fixed defaults (Location of Service TX), modifiers as a list. Radios and selects also carry the
  option's Label as an alternative text.
- The plan says when a dispute is not open yet; the cockpit fills nothing then.
- `BOT_API_VERSION` (1) must match the cockpit's `PREP_STUDIO_API`.

### Upgrade to v4.2

1. Replace `Code.gs`. No new tab, no new permission, no setup run needed.
2. **Deploy → Manage deployments → Edit → New version.** Keep the same web app URL: US Members paste it in the cockpit's Settings once.

## Upgrade from v4

1. Replace `Code.gs` and `Index.html` (and `DemoData.gs` if you use it).
2. Run **setup** once, as an admin, and approve the new email permission. It adds the **AccessRequests** tab and the Settings rows `NotifyAdminsOnRequest` and `NotifyRequester`. It also fills the full business profile of every seed billing entity: blank columns are filled, an unconfirmed I am a(n) is replaced, and values you entered are kept.
3. **Deploy → Manage deployments → Edit → New version**.

## Upgrade from v3

1. Replace `Code.gs`, `Index.html`, `Pdf.html` (and `DemoData.gs` if you use it).
2. Run **setup** once, as an admin. It is safe to run again; a second run changes nothing. It:
   - **Adds the new tabs:** Fields, Users, BillingEntities, AccessRequests.
   - **Adds the new columns:** Options `Key`, `Sort`, `Strict`; Files `LineKey`, `SameClaim`; the new Settings rows. New columns go at the end of an existing tab; the app finds columns by name.
   - **Renames** the Disputes column `Owner` to `RcmSpecialist`, and the Options list Owner to RcmSpecialist. Before that, the app reads `Owner` as RCM Specialist.
   - **Creates the Users tab:**
     - The v3 **Admin** list becomes Admins and the **UsDeskUser** list becomes US Members; those lists are then hidden.
     - Everyone who created or updated a non-demo dispute becomes an LB Member, because in v3 the whole Workspace could prepare disputes.
     - If there is still no Admin, the person running setup becomes one.
     - **Check Admin → Users afterwards:** add missing people, and set teams.
   - **Moves billing entities** from the Options tab to the BillingEntities tab, with profiles, counts and aliases (aliases go into the Aliases column).
   - **Gives the portal options their Key, Sort and Strict**, and seeds the new lists: YesNo, BundledPayment, ItemType, LineType, NipMethod, IdreStatus.
3. **Deploy → Manage deployments → Edit → New version**, so the same URL picks up the change.
4. Optional: run **installTriggers**.

## Upgrade from v2

Run the v4 `setup`: it does the v2 to v3 upgrade below and the v3 to v4 upgrade in one go.

1. Replace `Code.gs`, `Index.html`, `Pdf.html` (and `DemoData.gs` if you use it).
2. Run **setup** once. It is safe to run again; a second run changes nothing. It:
   - **Adds the new columns** at the end of each tab and never moves existing ones:
     - Disputes: `dispute_type`, `bundled_payment`, `batch_qualifies`, `fehb_enrollment_code`, `extension_reason`, `cooling_dispute_ref`, `coi_attest`, `nip_notified_date`, `nip_notified_method`, `idre_final`, `idre_status`.
     - LineItems: `state_attest`.
     - Files: `Size`.
   - **Moves saved disputes to the new fields:**
     - The v2 "What are you disputing today?" becomes the dispute type: "Single dispute" → A single dispute, not bundled; "A batched dispute" → A batched dispute; "A bundled dispute" → A single dispute, bundled. The line-item layout (`dispute_kind`) is derived from it.
     - The insurance provider types get the portal's spelling: "Group Health Plan" → "Group health plan", "Federal Employees Health Benefits (FEHB) carrier" → "Federal Employee Health Benefits (FEHB) carrier".
     - An empty "I am a(n)" is taken from the v2 health care designation.
     - Modifiers are rewritten as `25; 59`.
   - **Updates the lists:**
     - Renames "SILVER ALLIANCE LLC" and "CAPITAL HEALTH PLLC" to their legal names, "Silver Alliance, LLC" and "Capital Health, PLLC". Counts and profiles stay.
     - Merges "United Healthcare" into **UHC** and "BLUECROSS BLUESHIELD" into **BCBS**. The old names stay as hidden aliases.
     - Hides Health Plan Types that are not one of the portal's 7 options.
     - Drops the unused seed code 99281.
     - Adds every missing seed value.
3. **Deploy → Manage deployments → Edit → New version**, so the same URL picks up the change.
4. Look at disputes still in Draft or Returned. They may now need:
   - The batching tick box.
   - The group name, which is now required.
   - The conflict of interest attestation.
   - Claim numbers without symbols.
   - An extension reason, if they are past day 34.

## Seed lists

| List | Seed |
| --- | --- |
| BillingEntities tab | Our 24 billing entities with the full profile given by the business (Confirmed Yes): legal name, I am a(n) (provider or facility), TIN, NPI, group name "Totalcare ER, <site>", negotiations email, and the central mailing address and phone (6049 S. Hulen St., Fort Worth, TX 76132). Silver Alliance, LLC and Capital Health, PLLC keep their v2 spellings as Aliases. `setup` fills blank profile columns of existing rows, and replaces an unconfirmed I am a(n) with the business's value. An entity added later from a saved dispute shows a "not confirmed: check it" chip until it is confirmed. |
| Payer | The 124 non-initiating parties (plans, issuers, TPAs) given by the business. UMR, UHC, BCBS and Cigna have address-book profiles from the notices. Aliases: United Healthcare → UHC, BLUECROSS BLUESHIELD → BCBS, Health Now → HealthNow. BENEFITS HEALTHSMART and Healthsmart stay separate. |
| ServiceCode | 373 codes. Descriptions are seeded only for the 29 codes seen on the notices; the others are learned on first save. |
| HealthPlanType | The portal's 7 options (strict, with Keys) |
| PlanRole, ActingAs, ExtensionReason, DisputeType, ItemType, LineType, YesNo, BundledPayment, NipMethod, IdreStatus | The portal's options and fixed answers (strict, with Keys and Sort) |
| IdrEntity, PosCode, Modifier, ReturnReason, Holiday, State | As in v2 (ReturnReason adds "Duplicate line item") |
| Team, RcmSpecialist | Learned on save (Add new) |

**Legal names.** The entity names are the business's legal names, kept exactly as given (for example "Deerfield plains", "Silver choice", "Cedar Physcians", "WRFER University", "RSER Benbrook").

Check that "BENEFITS HEALTHSMART" and "Healthsmart" really are different TPAs.

**Portal characters.** The payer "GEHA (Government Employees Health Association, Inc.)" has parentheses, which the portal rejects in name fields. Use **Fix** when entering it, or reword it in **Admin → Lists**.

## The learning system

The **Options** tab is the single source for every list except the billing entities (their own tab). One row per value:

| Column | What it holds |
| --- | --- |
| List | The list name, such as `Payer` or `ServiceCode` |
| Key | A stable id the rules use, for portal options (blank otherwise) |
| Value | The value as it is typed into the portal |
| Label | A display name or description (for service codes, the description) |
| Data | Address-book profile as JSON (a payer's address, email and phone); `mergedInto` for aliases |
| Count | How many disputes or lines used it |
| LastUsed | When it was last saved |
| Source | `seed` (from setup) or `learned` (typed by a user) |
| Status | `Active`, or `Hidden` (never suggested) |
| Sort | Display order (portal lists) |
| Strict | `Yes`: the portal's exact wording, never learned |
| AddedBy, AddedAt | Who added it and when |

- **Suggestions while typing.** These fields take free typing, with suggestions ranked by Count, then LastUsed:
  - Health insurance plan or company, billing entity, IDRE.
  - Service code, modifiers, place of service.
  - Team, RCM Specialist (searchable boxes with Add new) and the return reason.

  The strict lists and State never learn new values.
- **Learn on save.** Every save of a page, a line item, a pasted set of lines or a return adds new values (Source `learned`, Count 1) and adds 1 to the Count of known ones. Saving the same dispute again does not count twice. Address-book lists keep the latest non-empty profile fields.
- **Address book.**
  - Picking a payer fills its contact fields.
  - Picking a billing entity fills I am a(n), Tax ID, NPI, the group name and the contact fields.
  - Picking a service code fills the description.
  - Only empty fields are filled, or fields that still hold the previously picked entity's values. **Refill from …** overwrites the rest.
- **Typo protection.** A value within 2 edits of a known one shows "Did you mean …?" (case, spaces and punctuation are ignored). For example, `SILVER ALLIANCE,LLC` suggests `Silver Alliance, LLC`. Values whose digits differ are never typos of each other.
- **Learned defaults.** For a field with DefaultMode Learned, the default is the value used most in the last `DefaultWindow` saves, when its share is at least `DefaultShare` and at least 5 records have the field. Otherwise it is the Default column. Fixed and None are set on the Fields tab. Defaults show with a **default** chip.

| Field | Seeded default (mode) |
| --- | --- |
| Team | the signed-in user's team (Fixed) |
| RCM Specialist | the signed-in LB Member's email (Fixed) |
| Location of Service | TX (Fixed, Locked) |
| Prior to 1/1/2022? | No |
| Health Plan Type | Either partially or fully self-insured ERISA group health plan |
| Consent to waive protections | No |
| What are you disputing today? | A batched dispute |
| Billing entity (provider name) | none, learned |
| Initiating party state | TX |
| IDRE legal business name | the most used one (Maximus Federal Services Inc at seed) |
| Third-party question | No |
| Type of item or service | Emergency item(s)/service(s) |
| Place of Service Code | 23 |
| Service Code Modifier(s) | blank |

## Settings

The **Settings** tab has one row per key. Edits take effect within a minute.

| Key | Default | What it does |
| --- | --- | --- |
| `LearningMode` | `On` | **On:** values users type are active at once. **Off:** they are added as Hidden and wait for an admin in **Lists**. |
| `DefaultWindow` | `50` | How many recent saved disputes (and line items) the learned defaults look at |
| `DefaultShare` | `0.8` | The share one value needs to become the default (0 to 1; `80%` also works) |
| `ComplexStates` | empty | States on CMS's Complex State list, comma separated (like `TX, NM`). Lines located in one of them need the state-specific attestation. **Open question:** is TX on the list? |
| `MaxFileMb` | `45` | Largest file, in MB (1 to 45: the Apps Script limit) |
| `DisputeMaxMb` | `500` | Total size of a dispute's portal files, in MB (1 to 500: the portal limit) |
| `GatewayFrom` | `2026-11-13` | Date the web form moves into the IDR Gateway (copy desk banner) |
| `GatewayBannerUntil` | `2027-01-15` | Last day the IDR Gateway banner shows (the form without sign-in ends that day) |
| `PortalSessionMinutes` | `60` | The portal's inactivity time-out (copy desk timer) |
| `PortalWarnMinutes` | `50` | When the copy desk timer warns |
| `StagingDays` | `7` | Days before staged uploads of never-saved disputes and lines are deleted |
| `NotifyAdminsOnRequest` | `Yes` | Email every active Admin when someone requests access |
| `NotifyRequester` | `Yes` | Email the person when their access request is approved or rejected |

The Settings tab and **Admin → Settings & fields** check every value. An invalid or unknown value is ignored: the default above is used, and a warning shows in Admin.

## Training phase and Insights

- Keep `LearningMode` = `On` for the first weeks.
- **Insights** (for everyone) shows:
  - The top values of each list.
  - The defaults now suggested.
  - The values added this week.
  - Filed disputes whose notice to the non-initiating party was **not sent on the filing day**.
- **Admin → Lists** lets admins reword, merge, hide or reactivate values, and see values that look like another one and names the portal would reject.
- Merging moves the uses and the profile into another value and hides the old one. Later saves of the old value count toward the new one.

## Demo data

Add `DemoData.gs` as a second script file (**+ → Script**, name it **DemoData**). Then run these from the editor's function menu:

| Function | What it does |
| --- | --- |
| `seedDemoData` | Creates 12 synthetic disputes, `IDR-DEMO-001` to `IDR-DEMO-012`, with synthetic documents in Drive. Running it again replaces them. |
| `demoUseLebanonView` / `demoUseUsView` / `demoUseAdminView` | Change your own role on the Users tab: LB Member (entry screens), US Member (copy desk), or back to Admin. Only an Admin, or the admin who switched away, can use them. Switching back to Admin, or any change an admin makes to that member on the Users tab, ends the switch. |
| `clearDemoData` | Deletes every `IDR-DEMO-` dispute, its rows and its Drive folder |

The demo data is all synthetic:
- Claim numbers start with `DEMO` and use letters and digits only, as the portal requires.
- Amounts, dates of service, people, portal dispute numbers and documents are made up.
- The payers, billing entities, IDR entities and service codes come from the seed lists.
- The open negotiation start dates are set so the window is open **on the day you seed** (012 is prepared ahead, on business day 25). Seed again on a later day to refresh them.

| Dispute | Stage | Shows |
| --- | --- | --- |
| 001 | Draft | Stopped after page 1 |
| 002 | Draft | Stopped part-way through the initiating party page |
| 003 | Draft | Batch with 2 lines, not yet finalized |
| 004 | Returned | Batch of 3; returned for "Wrong amount" (line 2 does not add up) |
| 005 | Ready | **Single Line Item – Not Bundled** (1 line, fully-insured plan) |
| 006 | Ready | **Single Line Item – Bundled**: the bundled item plus 2 components |
| 007 | Ready | Batch of 5 with a point of contact and modifiers `25; 59` |
| 008 | Ready | Batch of 12 |
| 009 | Ready | **Cooling off period extension**: business day 40, dispute reference and determination uploaded; dates of service more than 30 business days apart (allowed) |
| 010 | Filed | Notice sent the same day; IDR entity accepted |
| 011 | Filed | Single line item; notice sent the day after filing (shows the warning in Insights) |
| 012 | Ready | **Prepared ahead** (business day 25): on the US desk under "Not open yet", with Start portal entry and Mark as filed locked |

## Access and data

- Only active members on the **Users** tab can open the app; what they can do depends on their role (see [Roles](#roles)). The server checks the role for every action.
- Filed disputes are locked. LB Members cannot change a dispute once it is with the US desk; the US desk returns it first.
- Uploaded documents are stored in Drive under the account that deployed the app.
- Every save, upload, status change, list, user, entity, setting and field change is written to the **Log** tab.
- The seed lists hold business data only: our billing entities, payers, IDR entities and codes. No claim numbers, dates of service or account numbers from the notices are stored in the code, the lists or the demo data.

## Speed

- **Opening the app:** the first screen's data is built into the page, so it opens without a second server call.
- **Reading:** one request reads every tab a screen needs.
- **Writing:** each row is written in one call; a pasted set of lines is written in one call too.
- **Fewer round trips:** every save, upload and status change sends back the updated dispute.
- **Caches:**
  - The option rows (Options and BillingEntities, about 650) are cached for 10 minutes, in a compact form that stays under the 100 KB cache limit.
  - Settings and Fields are cached for 10 minutes, and Users for 2 minutes.
  - A save that learns, an admin change, or an edit to one of these tabs clears the matching cache.

## Limits and open questions

- **Open question:** is TX on CMS's Complex State list? If it is, set `ComplexStates` to `TX`, and every line will ask for the state-specific attestation.
- **Prepared ahead.** A dispute can go to the US desk before day 31, but it can only be filed from day 31. After day 34 it needs an extension reason to go to the US desk at all.
- **Alert texts.** The guide shows the portal's alerts for "prior to 1/1/2022" and "consent to waive" only as pictures. The Studio uses its own wording.
- **Batches with several start dates.** The open negotiation start date is entered once per dispute, as in the portal. The Studio cannot check that a notice was uploaded for each distinct start date.
- **Files.** Each file must be under `MaxFileMb` (at most 45 MB, the Apps Script limit).
- **Fields labels after code updates.** `setup` never changes existing Fields rows, so a reworded built-in label in a future version must be applied on the Fields tab (or the row deleted and `setup` run again).
- **Holidays.** The holiday list must be extended each year (2026 and 2027 are seeded).
