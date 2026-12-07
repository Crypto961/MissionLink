"""Pydantic schema for one IDR case row. All case validation lives here."""
from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationError, ValidationInfo, field_validator, model_validator

import config

# Exact portal options for "Health Plan Type" (IDR Gateway user guide, version 15.0).
PLAN_TYPES = (
    "Individual health insurance issuer",
    "Fully-insured ERISA group health plan",
    "Federal Employees Health Benefits (FEHB) carrier",
    "Either partially or fully self-insured ERISA group health plan",
    "Church plan",
    "Non-federal governmental plan (e.g., state or local government plan)",
    "No Plan/Issuer Response",
)

# Spreadsheet column -> model field, in queue order.
COLUMNS = {
    "Case_ID": "case_id",
    "Claim_Number": "claim_number",
    "Provider_NPI": "provider_npi",
    "Dispute_Amount": "dispute_amount",
    "Service_Code": "service_code",
    "Plan_Type": "plan_type",
    "Supporting_Doc_Path": "supporting_doc_path",
    "Status": "status",
    "Confirmation_Number": "confirmation_number",
}

CONFIRMATION_PATTERN = re.compile(r"^DISP-\d+$")


class CaseStatus(str, Enum):
    PENDING = "Pending"
    IN_REVIEW = "In Review"
    COMPLETED = "Completed"
    FAILED = "Failed"


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and not v.strip())


def _as_text(v: Any) -> Any:
    """Spreadsheets turn IDs into numbers (1234567890.0). Turn them back into text."""
    if _blank(v):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    if isinstance(v, int):
        return str(v)
    return str(v).strip() if isinstance(v, str) else v


def npi_check_digit_ok(npi: str) -> bool:
    """NPI check digit: Luhn over the prefix 80840 plus the first 9 digits."""
    digits = [int(c) for c in "80840" + npi[:9]]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return (10 - total % 10) % 10 == int(npi[9])


class IDRCase(BaseModel):
    """One dispute to prepare. Field aliases are the spreadsheet column names."""

    model_config = ConfigDict(populate_by_name=True, str_strip_whitespace=True, extra="ignore")

    case_id: str = Field(alias="Case_ID", min_length=1, max_length=40)
    claim_number: str = Field(alias="Claim_Number")
    provider_npi: str = Field(alias="Provider_NPI")
    dispute_amount: Decimal = Field(alias="Dispute_Amount")
    service_code: str = Field(alias="Service_Code")
    plan_type: str = Field(alias="Plan_Type")
    supporting_doc_path: Path = Field(alias="Supporting_Doc_Path")
    status: CaseStatus = Field(alias="Status", default=CaseStatus.PENDING)
    confirmation_number: Optional[str] = Field(alias="Confirmation_Number", default=None)

    @field_validator("case_id", "claim_number", "provider_npi", "service_code", "plan_type", "confirmation_number", mode="before")
    @classmethod
    def _text(cls, v: Any) -> Any:
        return _as_text(v)

    @field_validator("claim_number")
    @classmethod
    def _claim(cls, v: str) -> str:
        # Portal: up to 40 characters, letters and digits only.
        if not re.fullmatch(r"[A-Za-z0-9]{1,40}", v):
            raise ValueError("must be 1-40 letters or digits (no spaces or symbols)")
        return v

    @field_validator("provider_npi")
    @classmethod
    def _npi(cls, v: str) -> str:
        if not re.fullmatch(r"\d{10}", v):
            raise ValueError("must be exactly 10 digits")
        if not npi_check_digit_ok(v):
            raise ValueError("check digit does not match (not a valid NPI)")
        return v

    @field_validator("dispute_amount", mode="before")
    @classmethod
    def _amount_in(cls, v: Any) -> Any:
        if _blank(v):
            raise ValueError("is required")
        text = str(v).replace("$", "").replace(",", "").strip()
        try:
            return Decimal(text)
        except InvalidOperation as exc:
            raise ValueError("must be a number like 1250.00") from exc

    @field_validator("dispute_amount")
    @classmethod
    def _amount(cls, v: Decimal) -> Decimal:
        if v <= 0:
            raise ValueError("must be more than 0")
        if v.as_tuple().exponent < -2:
            raise ValueError("can have at most 2 decimal places")
        return v.quantize(Decimal("0.01"))

    @field_validator("service_code")
    @classmethod
    def _code(cls, v: str) -> str:
        # Portal: five-character code (CPT, HCPCS or PLA).
        if not re.fullmatch(r"[A-Za-z0-9]{5}", v):
            raise ValueError("must be exactly 5 letters or digits (e.g. 99284, A4670, 0202U)")
        return v.upper()

    @field_validator("plan_type")
    @classmethod
    def _plan(cls, v: str) -> str:
        for option in PLAN_TYPES:
            if v.casefold() == option.casefold():
                return option
        raise ValueError("must be one of the portal options: " + "; ".join(PLAN_TYPES))

    @field_validator("supporting_doc_path", mode="before")
    @classmethod
    def _doc_in(cls, v: Any) -> Any:
        if _blank(v):
            raise ValueError("is required")
        return v

    @field_validator("supporting_doc_path")
    @classmethod
    def _doc(cls, v: Path, info: ValidationInfo) -> Path:
        base = (info.context or {}).get("base_dir", config.BASE_DIR)
        path = v if v.is_absolute() else Path(base) / v
        if path.suffix.lower() not in config.ALLOWED_DOC_SUFFIXES:
            raise ValueError("file type must be one of " + ", ".join(config.ALLOWED_DOC_SUFFIXES))
        if not path.is_file():
            raise ValueError(f"file not found: {path}")
        if path.stat().st_size > config.MAX_DISPUTE_UPLOAD_MB * 1024 * 1024:
            raise ValueError(f"file is larger than the portal's {config.MAX_DISPUTE_UPLOAD_MB} MB limit")
        return path.resolve()

    @field_validator("status", mode="before")
    @classmethod
    def _status_in(cls, v: Any) -> Any:
        if _blank(v):
            return CaseStatus.PENDING
        for s in CaseStatus:
            if str(v).strip().casefold() == s.value.casefold():
                return s
        return v

    @field_validator("confirmation_number")
    @classmethod
    def _confirmation(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not CONFIRMATION_PATTERN.fullmatch(v):
            raise ValueError("must look like DISP-1234567")
        return v

    @model_validator(mode="after")
    def _completed_needs_confirmation(self) -> "IDRCase":
        if self.status is CaseStatus.COMPLETED and not self.confirmation_number:
            raise ValueError("a Completed case needs the portal confirmation number")
        return self

    @property
    def ready_to_launch(self) -> bool:
        return self.status in (CaseStatus.PENDING, CaseStatus.FAILED, CaseStatus.IN_REVIEW)

    def portal_values(self) -> dict[str, str]:
        """Values exactly as they are typed into the portal, keyed like portal_selectors.FIELDS."""
        return {
            "claim_number": self.claim_number,
            "provider_npi": self.provider_npi,
            "dispute_amount": f"{self.dispute_amount:.2f}",
            "service_code": self.service_code,
            "plan_type": self.plan_type,
        }


def validate_row(row: dict[str, Any], base_dir: Path | None = None) -> tuple[Optional[IDRCase], list[str]]:
    """Validate one spreadsheet row. Returns (case or None, readable error messages)."""
    try:
        case = IDRCase.model_validate(row, context={"base_dir": base_dir or config.BASE_DIR})
        return case, []
    except ValidationError as exc:
        errors = []
        for err in exc.errors():
            loc = err.get("loc") or ()
            field = next((col for col, name in COLUMNS.items() if loc and loc[0] in (col, name)), None)
            msg = err["msg"].removeprefix("Value error, ")
            errors.append(f"{field}: {msg}" if field else msg)
        return None, errors
