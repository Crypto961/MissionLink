"""The fill plan Prep Studio sends (botFillPlan in Code.gs), and the checks the cockpit runs before launch.

Prep Studio already validated the dispute before it went to the US desk. These checks are a second
look at what actually arrived: shapes, portal formats and the documents on disk.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field

import config

READY = "Ready for US desk"
FILED = "Filed"
CONFIRMATION_PATTERN = re.compile(r"^DISP-\d+$")

FieldValue = Union[str, bool, list[str], None]


class _Model(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")


class PlanFile(_Model):
    file_id: str = Field(alias="fileId")
    name: str
    size: int = 0


class PlanField(_Model):
    key: str
    label: str
    type: str  # text email phone zip money date textarea combo select radio checkboxes check file
    required: bool = False
    value: FieldValue = None
    alt: Optional[str] = None  # the option's longer portal wording, tried when value does not match
    options_list: Optional[str] = Field(alias="list", default=None)
    files: list[PlanFile] = Field(default_factory=list)

    @property
    def blank(self) -> bool:
        if self.type == "file":
            return not self.files
        if self.type == "check":
            return self.value is not True
        return self.value in (None, "", [])

    def shown(self) -> str:
        """The value as the cockpit shows it."""
        if self.type == "file":
            return ", ".join(f.name for f in self.files) or "(no file)"
        if self.type == "check":
            return "Tick" if self.value else "Leave unticked"
        if isinstance(self.value, list):
            return "; ".join(self.value) or "(blank)"
        return str(self.value) if self.value not in (None, "") else "(blank: leave empty)"


class PlanSection(_Model):
    title: str = ""
    fields: list[PlanField] = Field(default_factory=list)


class PlanPage(_Model):
    id: str
    title: str
    step: str = ""
    sections: list[PlanSection] = Field(default_factory=list)

    def fields(self) -> list[PlanField]:
        return [f for s in self.sections for f in s.fields]


class PlanLine(_Model):
    line_no: int = Field(alias="lineNo")
    line_type: str = Field(alias="lineType", default="")
    fields: list[PlanField] = Field(default_factory=list)

    def get(self, key: str) -> Optional[PlanField]:
        return next((f for f in self.fields if f.key == key), None)


class Deadline(_Model):
    band: str = ""
    opens: str = ""
    initiate_by: str = Field(alias="initiateBy", default="")
    days_left: Union[int, str, None] = Field(alias="daysLeft", default=None)


class PageRef(_Model):
    id: str
    title: str
    step: str = ""


class FillPlan(_Model):
    api: int
    id: str
    status: str
    kind: str
    dispute_type: str = Field(alias="disputeType", default="")
    batch_qualifies: bool = Field(alias="batchQualifies", default=False)
    provider_name: str = Field(alias="providerName", default="")
    plan_name: str = Field(alias="planName", default="")
    on_start_date: str = Field(alias="onStartDate", default="")
    deadline: Optional[Deadline] = None
    not_open: bool = Field(alias="notOpen", default=False)
    portal_number: str = Field(alias="portalNumber", default="")
    warnings: list[str] = Field(default_factory=list)
    pages: list[PlanPage]
    line_page: PageRef = Field(alias="linePage")
    lines: list[PlanLine]
    final_page: PlanPage = Field(alias="finalPage")
    review_page: PageRef = Field(alias="reviewPage")
    portal_bytes: int = Field(alias="portalBytes", default=0)

    @property
    def batched(self) -> bool:
        return self.dispute_type == "batched"

    def all_pages(self) -> list[PlanPage]:
        return [*self.pages, self.final_page]

    def all_fields(self) -> list[PlanField]:
        return [f for p in self.all_pages() for f in p.fields()] + [f for l in self.lines for f in l.fields]

    def documents(self) -> list[PlanFile]:
        """Every document once (a claim's QPA file can sit on several lines)."""
        seen: dict[str, PlanFile] = {}
        for f in self.all_fields():
            for doc in f.files:
                seen.setdefault(doc.file_id, doc)
        return list(seen.values())


class QueueItem(_Model):
    """One row of Prep Studio's list (listDisputes)."""

    id: str
    status: str
    team: str = ""
    rcm: str = ""
    plan: str = ""
    kind: str = ""
    lines: int = 0
    initiate_by: str = Field(alias="initiateBy", default="")
    days_left: Union[int, str, None] = Field(alias="daysLeft", default=None)
    band: str = ""
    opens: str = ""
    portal_number: str = Field(alias="portalNumber", default="")
    extension: bool = False


class Hello(_Model):
    api: int
    app: str = ""
    email: str
    name: str = ""
    role: str
    today: str
    nip_methods: list[str] = Field(alias="nipMethods", default_factory=list)
    session_minutes: int = Field(alias="sessionMinutes", default=60)
    warn_minutes: int = Field(alias="warnMinutes", default=50)
    dispute_max_mb: int = Field(alias="disputeMaxMb", default=500)


# Portal formats, as Prep Studio's schema states them (pattern on the field). Keys are field keys.
FORMATS = {
    "tin": (r"^\d{9}$", "must be 9 digits"),
    "npi": (r"^\d{10}$", "must be 10 digits"),
    "claim_number": (r"^[A-Za-z0-9]{1,40}$", "must be up to 40 letters and digits"),
    "service_code": (r"^[A-Za-z0-9]{5}$", "must be 5 letters or digits"),
    "pos_code": (r"^\d{2}$", "must be 2 digits"),
    "cooling_dispute_ref": (r"^DISP-\d+$", "must look like DISP-123456"),
    "fehb_enrollment_code": (r"^\d{3}$", "must be 3 digits"),
}
TYPE_FORMATS = {
    "date": (r"^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}, \d{4}$", "must look like Sep 15, 2026"),
    "money": (r"^-?\d+\.\d{2}$", "must be an amount like 1234.50"),
    "zip": (r"^\d{5}(-\d{4})?$", "must be a ZIP code"),
}


def plan_problems(plan: FillPlan, files: Optional[dict[str, Path]] = None) -> list[str]:
    """What stops the bot from launching. files: file_id -> downloaded path (None: not downloaded yet)."""
    problems: list[str] = []
    if plan.api != config.PREP_STUDIO_API:
        problems.append(f"Prep Studio sends plan version {plan.api}; this cockpit reads version {config.PREP_STUDIO_API}. Update one of them.")
    if plan.status != READY:
        problems.append(f"The dispute is {plan.status}. The bot only fills disputes that are {READY}.")
    if plan.not_open and plan.deadline:
        problems.append(f"Not open yet: the filing window opens {plan.deadline.opens}.")
    if not plan.lines:
        problems.append("The dispute has no line items.")
    if plan.batched and len(plan.lines) < 2:
        problems.append("A batched dispute needs two or more line items.")
    if plan.batched and not plan.batch_qualifies:
        problems.append("Batched, but the batching questions were not confirmed in Prep Studio.")

    def where(f: PlanField, line: Optional[PlanLine]) -> str:
        return (f"Line {line.line_no}: " if line else "") + f.label.rstrip(":")[:70]

    def check(f: PlanField, line: Optional[PlanLine] = None) -> None:
        if f.required and f.blank:
            problems.append(f"{where(f, line)} is required but empty.")
            return
        if f.blank or not isinstance(f.value, str):
            return
        rule = FORMATS.get(f.key) or TYPE_FORMATS.get(f.type)
        if rule and not re.fullmatch(rule[0], f.value):
            problems.append(f"{where(f, line)} {rule[1]} (got {f.value!r}).")

    for page in plan.all_pages():
        for f in page.fields():
            check(f)
    for line in plan.lines:
        for f in line.fields:
            check(f, line)
    mods = [f for l in plan.lines for f in l.fields if f.key == "modifiers" and isinstance(f.value, list)]
    for f in mods:
        if len(f.value) > 4 or any(not re.fullmatch(r"[A-Za-z0-9]{2}", m) for m in f.value):
            problems.append(f"Modifiers must be up to 4 codes of 2 characters (got {'; '.join(f.value)}).")

    docs = plan.documents()
    total = sum(d.size for d in docs)
    if total > config.MAX_DISPUTE_UPLOAD_MB * 1024 * 1024:
        problems.append(f"Documents total {total / 1048576:.0f} MB; the portal limit is {config.MAX_DISPUTE_UPLOAD_MB} MB.")
    if files is not None:
        for d in docs:
            path = files.get(d.file_id)
            if path is None or not path.is_file():
                problems.append(f"Document not downloaded: {d.name}")
    return problems
