from decimal import Decimal

import pytest

from case_queue import CaseQueue
from models import CaseStatus, IDRCase, npi_check_digit_ok, validate_row


def good_row(sample_xlsx):
    return CaseQueue.load(sample_xlsx).rows()[0].raw


def test_sample_cases_all_valid(sample_xlsx):
    rows = CaseQueue.load(sample_xlsx).rows()
    assert len(rows) == 3
    assert all(r.case and not r.errors for r in rows), [r.errors for r in rows]
    assert {r.case.status for r in rows} == {CaseStatus.PENDING}


def test_npi_check_digit():
    assert npi_check_digit_ok("1234567893")  # CMS published example
    assert not npi_check_digit_ok("1234567890")


@pytest.mark.parametrize("column,value,message", [
    ("Claim_Number", "ABC 123", "letters or digits"),
    ("Claim_Number", "A" * 41, "letters or digits"),
    ("Provider_NPI", "12345", "10 digits"),
    ("Provider_NPI", "1234567890", "check digit"),
    ("Dispute_Amount", "-5", "more than 0"),
    ("Dispute_Amount", "12.345", "2 decimal"),
    ("Dispute_Amount", "abc", "number"),
    ("Service_Code", "9928", "5 letters"),
    ("Plan_Type", "PPO", "portal options"),
    ("Supporting_Doc_Path", "sample_docs/missing.pdf", "not found"),
    ("Supporting_Doc_Path", "notes.exe", "file type"),
    ("Confirmation_Number", "12345", "DISP-"),
])
def test_bad_values_are_reported_by_column(sample_xlsx, column, value, message):
    row = {**good_row(sample_xlsx), column: value}
    case, errors = validate_row(row, base_dir=sample_xlsx.parent)
    assert case is None
    assert any(e.startswith(column) and message in e for e in errors), errors


def test_normalising(sample_xlsx):
    row = {**good_row(sample_xlsx), "Dispute_Amount": "$1,234.5", "Service_Code": "a4670",
           "Plan_Type": "church PLAN", "Provider_NPI": 1900000013.0, "Status": "  completed ",
           "Confirmation_Number": "DISP-42"}
    case, errors = validate_row(row, base_dir=sample_xlsx.parent)
    assert errors == []
    assert case.dispute_amount == Decimal("1234.50")
    assert case.portal_values()["dispute_amount"] == "1234.50"
    assert case.service_code == "A4670"
    assert case.plan_type == "Church plan"
    assert case.provider_npi == "1900000013"
    assert case.status is CaseStatus.COMPLETED and not case.ready_to_launch


def test_completed_needs_confirmation(sample_xlsx):
    _, errors = validate_row({**good_row(sample_xlsx), "Status": "Completed"}, base_dir=sample_xlsx.parent)
    assert any("confirmation number" in e for e in errors)


def test_queue_round_trip_keeps_extra_columns(sample_xlsx, tmp_path):
    q = CaseQueue.load(sample_xlsx)
    q.frame["Notes"] = "keep me"
    with pytest.raises(ValueError):
        q.set_status("IDR-DEMO-001", CaseStatus.COMPLETED, "not-a-number")
    q.set_status("IDR-DEMO-001", CaseStatus.COMPLETED, "DISP-7654321")
    out = q.save(sample_xlsx.parent / "out.xlsx")
    again = CaseQueue.load(out)
    row = again.find("IDR-DEMO-001")
    assert row.case and row.case.status is CaseStatus.COMPLETED
    assert row.case.confirmation_number == "DISP-7654321"
    assert again.frame["Notes"].iloc[0] == "keep me"
    assert again.find("IDR-DEMO-002").status == "Pending"


def test_csv_queue(sample_xlsx, tmp_path):
    q = CaseQueue.load(sample_xlsx)
    csv_path = sample_xlsx.parent / "cases.csv"
    q.frame.to_csv(csv_path, index=False)
    rows = CaseQueue.load(csv_path).rows()
    assert all(r.case for r in rows)
    assert rows[0].case.provider_npi == "1900000013"


def test_upload_rejects_other_types(tmp_path):
    with pytest.raises(ValueError):
        CaseQueue.from_upload(b"x", "cases.txt", tmp_path / "cases")


def test_model_accepts_field_names():
    with pytest.raises(Exception):
        IDRCase(case_id="X")  # missing required fields
