"""Load and save the case queue (.xlsx or .csv). Unknown columns are kept as they are."""
from __future__ import annotations

import io
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd

from models import COLUMNS, CaseStatus, IDRCase, validate_row

SUPPORTED_SUFFIXES = (".xlsx", ".csv")


@dataclass
class CaseRow:
    index: int
    raw: dict[str, Any]
    case: Optional[IDRCase]
    errors: list[str] = field(default_factory=list)

    @property
    def case_id(self) -> str:
        value = self.raw.get("Case_ID")
        return "" if value is None or pd.isna(value) else str(value)

    @property
    def status(self) -> str:
        value = self.raw.get("Status")
        return CaseStatus.PENDING.value if value is None or pd.isna(value) or not str(value).strip() else str(value)


class CaseQueue:
    """A queue file in memory. Every cell is kept as text so IDs like 0202U never lose characters."""

    def __init__(self, frame: pd.DataFrame, path: Optional[Path]):
        self.path = path
        for col in COLUMNS:
            if col not in frame.columns:
                frame[col] = None
        self.frame = frame
        self.base_dir = path.parent if path else None

    # Loading ------------------------------------------------------------------------------------
    @classmethod
    def load(cls, path: Path | str) -> "CaseQueue":
        path = Path(path)
        return cls(_read(path.read_bytes(), path.suffix.lower()), path)

    @classmethod
    def from_upload(cls, data: bytes, filename: str, save_to: Path) -> "CaseQueue":
        """An uploaded file is copied to save_to, so updates have a file to go back to."""
        suffix = Path(filename).suffix.lower()
        frame = _read(data, suffix)
        save_to = save_to.with_suffix(suffix)
        save_to.parent.mkdir(parents=True, exist_ok=True)
        save_to.write_bytes(data)
        return cls(frame, save_to)

    # Rows ---------------------------------------------------------------------------------------
    def rows(self, base_dir: Optional[Path] = None) -> list[CaseRow]:
        out = []
        for i, rec in enumerate(self.frame.to_dict(orient="records")):
            clean = {k: (None if v is None or (isinstance(v, float) and pd.isna(v)) else v) for k, v in rec.items()}
            case, errors = validate_row(clean, base_dir=base_dir or self.base_dir)
            out.append(CaseRow(index=i, raw=clean, case=case, errors=errors))
        return out

    def find(self, case_id: str) -> CaseRow:
        for row in self.rows():
            if row.case_id == case_id:
                return row
        raise KeyError(f"Case {case_id} is not in the queue")

    def duplicate_ids(self) -> list[str]:
        ids = self.frame["Case_ID"].dropna().astype(str)
        return sorted(set(ids[ids.duplicated()]))

    # Updates ------------------------------------------------------------------------------------
    def set_status(self, case_id: str, status: CaseStatus, confirmation_number: Optional[str] = None) -> None:
        mask = self.frame["Case_ID"].astype(str) == case_id
        if not mask.any():
            raise KeyError(f"Case {case_id} is not in the queue")
        if status is CaseStatus.COMPLETED:
            # Validate the full row as it would be saved, so a bad number never reaches the file.
            row = self.frame[mask].iloc[0].to_dict()
            row.update({"Status": status.value, "Confirmation_Number": confirmation_number})
            case, errors = validate_row(row, base_dir=self.base_dir)
            confirmation_errors = [e for e in errors if e.startswith(("Confirmation_Number", "a Completed"))]
            if confirmation_errors or not confirmation_number:
                raise ValueError("; ".join(confirmation_errors) or "A confirmation number is required")
        self.frame = self.frame.astype(object)
        self.frame.loc[mask, "Status"] = status.value
        if confirmation_number is not None:
            self.frame.loc[mask, "Confirmation_Number"] = confirmation_number
        self.frame.loc[mask, "Last_Updated"] = datetime.now().isoformat(timespec="seconds")

    def save(self, path: Optional[Path] = None) -> Path:
        target = Path(path or self.path or "")
        if not target.suffix:
            raise ValueError("No file to save to")
        target.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the target, then replace it, so a crash never leaves half a file.
        fd, tmp = tempfile.mkstemp(suffix=target.suffix, dir=target.parent)
        os.close(fd)
        try:
            if target.suffix.lower() == ".csv":
                self.frame.to_csv(tmp, index=False)
            else:
                self.frame.to_excel(tmp, index=False, sheet_name="Cases")
            os.replace(tmp, target)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return target

    def to_bytes(self) -> bytes:
        buf = io.BytesIO()
        if self.path and self.path.suffix.lower() == ".csv":
            buf.write(self.frame.to_csv(index=False).encode())
        else:
            self.frame.to_excel(buf, index=False, sheet_name="Cases")
        return buf.getvalue()


def _read(data: bytes, suffix: str) -> pd.DataFrame:
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Use an .xlsx or .csv file (got {suffix or 'no extension'})")
    if suffix == ".csv":
        frame = pd.read_csv(io.BytesIO(data), dtype=str, keep_default_na=False, na_values=[""])
    else:
        frame = pd.read_excel(io.BytesIO(data), dtype=str, engine="openpyxl")
    frame.columns = [str(c).strip() for c in frame.columns]
    return frame.dropna(how="all")
