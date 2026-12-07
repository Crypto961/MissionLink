"""Write sample_cases.xlsx (3 synthetic IDR cases) and small mock PDFs in sample_docs/.

Everything here is made up. Claim numbers start with DEMO, NPIs are random numbers with a valid
check digit, and the PDFs contain only the words "SYNTHETIC TEST DOCUMENT".
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import config  # noqa: E402
from models import COLUMNS, npi_check_digit_ok  # noqa: E402


def with_check_digit(first9: str) -> str:
    for d in "0123456789":
        if npi_check_digit_ok(first9 + d):
            return first9 + d
    raise ValueError(first9)


CASES = [
    {
        "Case_ID": "IDR-DEMO-001",
        "Claim_Number": "DEMO2026ER000101",
        "Provider_NPI": with_check_digit("190000001"),
        "Dispute_Amount": "1842.50",
        "Service_Code": "99285",
        "Plan_Type": "Fully-insured ERISA group health plan",
        "Supporting_Doc_Path": "sample_docs/IDR-DEMO-001_open_negotiation.pdf",
    },
    {
        "Case_ID": "IDR-DEMO-002",
        "Claim_Number": "DEMO2026ER000102",
        "Provider_NPI": with_check_digit("190000002"),
        "Dispute_Amount": "1265.00",
        "Service_Code": "99284",
        "Plan_Type": "Either partially or fully self-insured ERISA group health plan",
        "Supporting_Doc_Path": "sample_docs/IDR-DEMO-002_open_negotiation.pdf",
    },
    {
        "Case_ID": "IDR-DEMO-003",
        "Claim_Number": "DEMO2026RAD000103",
        "Provider_NPI": with_check_digit("190000003"),
        "Dispute_Amount": "612.75",
        "Service_Code": "70450",
        "Plan_Type": "Individual health insurance issuer",
        "Supporting_Doc_Path": "sample_docs/IDR-DEMO-003_open_negotiation.pdf",
    },
]


def tiny_pdf(text: str) -> bytes:
    """A valid one-page PDF with one line of text, built by hand (no extra dependency)."""
    stream = f"BT /F1 14 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def main(target: Path = config.SAMPLE_CASES_PATH) -> Path:
    config.SAMPLE_DOCS_DIR.mkdir(exist_ok=True)
    for case in CASES:
        doc = config.BASE_DIR / case["Supporting_Doc_Path"]
        doc.write_bytes(tiny_pdf(f"SYNTHETIC TEST DOCUMENT - {case['Case_ID']} - not a real claim"))
    rows = [{**c, "Status": "Pending", "Confirmation_Number": ""} for c in CASES]
    pd.DataFrame(rows, columns=list(COLUMNS)).to_excel(target, index=False, sheet_name="Cases")
    print(f"Wrote {target} and {len(CASES)} documents in {config.SAMPLE_DOCS_DIR}")
    return target


if __name__ == "__main__":
    main()
