"""How the bot recognizes portal pages, sections and fields. Every portal DOM assumption lives here.

The bot finds fields the way a person does: the page by its heading, the section by its title, the
field by its label. Labels and titles come from Prep Studio's schema, which follows the portal's
wording (IDR Gateway user guide v15.0). When the real portal differs, record it with
`playwright codegen` and put the recorded selector in FIELD_OVERRIDES (it wins over the label).
"""
from __future__ import annotations

# Pages ------------------------------------------------------------------------------------------
# A page is recognized by a visible heading with the page title (case and spacing ignored).
PAGE_HEADING = "h1, h2, h3, [role='heading']"
# The container of a page: the nearest ancestor of its heading that is one of these.
PAGE_CONTAINER_XPATH = "xpath=ancestor::*[self::section or self::form or self::main or @role='main' or @role='region'][1]"
# Extra heading texts per page id, when the portal words a title differently from Prep Studio.
PAGE_TITLE_ALIASES: dict[str, tuple[str, ...]] = {
    "review": ("Review and Submit",),
}
# Shown after the person submits; the bot reads the dispute number from it (DISP-...).
CONFIRMATION_HEADING = ("Dispute submitted", "Confirmation", "Thank you")
CONFIRMATION_NUMBER = ("[data-testid='dispute-number']", "text=/DISP-\\d+/")

# Sections ---------------------------------------------------------------------------------------
# A section is the nearest container of a title element whose text is the section title.
SECTION_TITLE = "legend, h3, h4, h5, [role='heading']"
SECTION_CONTAINER_XPATH = "xpath=ancestor::*[self::fieldset or self::section or @role='group' or @role='region' or contains(@class, 'section')][1]"

# Fields -----------------------------------------------------------------------------------------
# Recorded selectors that replace the label lookup for one field key (the key in Prep Studio's
# schema, e.g. "claim_number", "prov_email"). Each value is an ordered list; the first visible one wins.
# Line item fields use the same keys. Example after codegen:
#   "claim_number": ("input[name='claimNumber']", "internal:label=\"Claim Number\""),
FIELD_OVERRIDES: dict[str, tuple[str, ...]] = {}
# Alternative label texts, when the portal words a label differently from Prep Studio.
LABEL_ALIASES: dict[str, tuple[str, ...]] = {
    "on_start_date": ("Open negotiation period start date",),
}
# Prep Studio fields that are not portal fields. batch_qualifies is the batching pop-up the person
# answers; line_type is set by the portal for bundled disputes.
NOT_ON_PORTAL = ("batch_qualifies", "line_type")

# Line items -------------------------------------------------------------------------------------
# The line page shows one line form at a time. After the person clicks "Save & Add Another" the form
# is empty again and the bot fills the next line. These fields tell whether the form holds a line.
LINE_FORM_MARKERS = ("claim_number", "description")
# The "line items added" table, when the portal shows one: (table, its rows). Counts saved lines.
LINE_SAVED_ROWS = (("#line-table", "#line-table tbody tr"), ("table[aria-label*='line item' i]", "table[aria-label*='line item' i] tbody tr"))

# Things the bot must never click ----------------------------------------------------------------
# The bot only types, picks options, ticks boxes and attaches files. It refuses to click buttons and
# links of any kind, and anything matching these, even if a selector above points at it.
NEVER_CLICK = (
    "button", "a[href]", "input[type='submit']", "input[type='button']", "input[type='reset']", "input[type='image']",
    "[role='button']", "[role='link']", "[role='tab']", "[role='menuitem']",
)
# Words that mark navigation or submission controls, matched against an element's accessible text.
NAV_WORDS = r"\b(submit|next|continue|save|back|previous|cancel|add another|start|sign|log ?(in|out)|delete|remove)\b"
# The portal's final Submit, highlighted for the person on the review page.
SUBMIT_BUTTON = ("#submit-dispute", "button[type='submit']", "button:has-text('Submit')")
