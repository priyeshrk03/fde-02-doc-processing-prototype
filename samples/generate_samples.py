"""Generate the ILLUSTRATIVE sample dispute documents in samples/.

All names, emails, phone numbers, IDs and amounts are synthetic. Run:  python samples/generate_samples.py
Requires fpdf2 (in requirements-dev.txt).
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).parent
BANNER = "ILLUSTRATIVE SAMPLE - synthetic data for the FDE portfolio, not a real document"

DOCS: dict[str, list[str]] = {
    "cb_visa_clean.pdf": [
        "Northbridge Merchant Services - Chargeback Notification",
        BANNER,
        "",
        "Case ID: CB-88120",
        "ARN: 24492156310000000000001",
        "Card Network: Visa",
        "Reason Code: 13.2 (Cancelled Recurring Transaction)",
        "",
        "Merchant Name: DriveSub Subscriptions Inc.",
        "Transaction ID: TXN-2026-110301",
        "Transaction Date: 2026-11-03",
        "Disputed Amount: 149.00 USD",
        "",
        "Cardholder Name: Maya Fernandes",
        "Cardholder Email: maya.fernandes@example.com",
        "Card Number: XXXX XXXX XXXX 4242",
        "Customer ID: C-1001",
        "",
        "Response Due Date: 2026-12-28",
        "Please submit compelling evidence through the merchant portal before the due date.",
    ],
    "cb_mastercard_amount_mismatch.pdf": [
        "Northbridge Merchant Services - Chargeback Notification",
        BANNER,
        "",
        "Case ID: CB-88177",
        "Card Network: Mastercard",
        "Reason Code: 4853",
        "Merchant Name: DriveSub Subscriptions Inc.",
        "Transaction ID: TXN-2026-110502",
        "Transaction Date: 5 Nov 2026",
        "Disputed Amount: USD 189.00",
        "Cardholder Name: Arjun Mehta",
        "Cardholder Email: arjun.mehta@example.com",
        "Card ending in 5454",
        "Response Due Date: December 30, 2026",
    ],
    "pre_arb_wrong_transaction.pdf": [
        "Northbridge Merchant Services - Pre-Arbitration Notice",
        BANNER,
        "",
        "Case ID: PA-30215",
        "Card Network: Visa",
        "Reason Code: 13.1",
        "Merchant Name: DriveSub Subscriptions Inc.",
        "Transaction ID: TXN-2026-110904",
        "Transaction Date: 2026-11-09",
        "Disputed Amount: 320.00 USD",
        "Cardholder Name: Maya Fernandes",
        "Cardholder Email: maya.fernandes@example.com",
        "Cardholder Phone: +1 415 555 0101",
        "Card Number: XXXX-XXXX-XXXX-4242",
        "Response Due Date: 2026-12-22",
    ],
    "retrieval_identity_conflict.txt": [
        "RETRIEVAL REQUEST - Request for copy of transaction records",
        BANNER,
        "",
        "Case Number: RR-55102",
        "Network: Visa",
        "Merchant: DriveSub Subscriptions Inc.",
        "Transaction Reference: TXN-2026-111203",
        "Transaction Date: 12 November 2026",
        "Amount: 62.50 USD",
        "Customer Email: arjun.m.personal@example.org",
        "Customer Phone: +1 (415) 555-0103",
        "Card ending in 1881",
        "Respond By: 2026-12-24",
        "",
        "Please provide the signed rental agreement and itemised toll statement.",
    ],
    "complaint_email.txt": [
        "From: Arjun M <arjun.m.personal@example.org>",
        "To: support@drivesub.example",
        "Subject: Charged twice for my subscription",
        "",
        "[" + BANNER + "]",
        "",
        "Hi, I was charged $149.00 on November 5, 2026 for my car subscription but I had already",
        "paused my plan. My bank says I can raise a chargeback, but I'd rather you just fix it.",
        "Please refund the charge. My phone is +1 415 555 0112 if you need to call.",
        "",
        "Thanks,",
        "Arjun",
    ],
}


def write_pdf(path: Path, lines: list[str]) -> None:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.set_creation_date(datetime(2026, 12, 1, tzinfo=UTC))  # fixed date: reproducible files
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in lines:
        pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(path))


def main() -> None:
    for name, lines in DOCS.items():
        path = HERE / name
        if name.endswith(".pdf"):
            write_pdf(path, lines)
        else:
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"wrote {path.relative_to(HERE.parent)}")


if __name__ == "__main__":
    main()
