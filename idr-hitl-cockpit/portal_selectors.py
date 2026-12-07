"""Every portal DOM selector, in one place.

Each entry is an ordered list: the first selector that matches wins, the rest are fallbacks.
To remap the real portal, run `playwright codegen` (see README), put the recorded selector first
and keep the older ones below it. Field keys must match IDRCase.portal_values().
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FieldSpec:
    section: str
    kind: str  # "text" | "select" | "file"
    selectors: tuple[str, ...]
    label: str


# Shown once the operator is signed in (after login and MFA) and the form is on screen.
FORM_READY = (
    "#idr-initiation-form",
    "form[name='noticeOfInitiation']",
    "h1:has-text('Notice of IDR Initiation')",
)

# Sections in portal order. The bot fills a section, then clicks Continue to reach the next.
SECTION_ORDER = ("qualification", "initiating_party", "line_items", "documents", "review")

SECTION_READY = {
    "qualification": ("section#qualification:visible", "[data-section='qualification']:visible"),
    "initiating_party": ("section#initiating-party:visible", "[data-section='initiating_party']:visible"),
    "line_items": ("section#line-items:visible", "[data-section='line_items']:visible"),
    "documents": ("section#documents:visible", "[data-section='documents']:visible"),
    "review": ("section#review:visible", "[data-section='review']:visible"),
}

# "Continue" inside the visible section. Clicking it is allowed: it only moves between pages.
CONTINUE_BUTTON = (
    "section:visible button[data-action='continue']",
    "section:visible button:has-text('Continue')",
)

FIELDS: dict[str, FieldSpec] = {
    "plan_type": FieldSpec(
        "qualification", "select",
        ("#healthPlanType", "select[name='healthPlanType']", "select[aria-label='Health Plan Type']"),
        "Health Plan Type",
    ),
    "provider_npi": FieldSpec(
        "initiating_party", "text",
        ("#providerNpi", "input[name='providerNpi']", "input[aria-label='National Provider Identifier (NPI)']"),
        "National Provider Identifier (NPI)",
    ),
    "claim_number": FieldSpec(
        "line_items", "text",
        ("#claimNumber", "input[name='claimNumber']", "input[aria-label='Claim Number']"),
        "Claim Number",
    ),
    "service_code": FieldSpec(
        "line_items", "text",
        ("#serviceCode", "input[name='serviceCode']", "input[aria-label='Service Code']"),
        "Service Code",
    ),
    "dispute_amount": FieldSpec(
        "line_items", "text",
        ("#qpaAmount", "input[name='qpaAmount']", "input[aria-label='Qualifying Payment Amount (QPA)']"),
        "Qualifying Payment Amount (QPA)",
    ),
    "supporting_doc": FieldSpec(
        "documents", "file",
        ("#supportingDocs", "input[type='file'][name='supportingDocs']", "section:visible input[type='file']"),
        "Supporting documentation",
    ),
}

# The final Submit. The bot must NEVER click it; IDRBot._click refuses any match.
SUBMIT_BUTTON = (
    "#submit-dispute",
    "button[type='submit']",
    "input[type='submit']",
    "button:has-text('Submit')",
)

# Shown by the portal after a person submits; the bot only reads it to suggest the number.
CONFIRMATION_NUMBER = (
    "[data-testid='dispute-number']",
    "#confirmation .dispute-number",
)
