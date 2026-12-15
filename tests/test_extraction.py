import pytest

from app.providers.mock import MockExtractor, classify
from app.schemas import DocumentType
from app.text_extraction import UnsupportedDocument, extract_text
from tests.conftest import SAMPLES


def extract(name: str):
    text = extract_text(name, (SAMPLES / name).read_bytes())
    return MockExtractor().extract(text)


EXPECTED = {
    "cb_visa_clean.pdf": (
        DocumentType.CHARGEBACK_NOTIFICATION,
        {
            "transaction_id": "TXN-2026-110301",
            "case_id": "CB-88120",
            "arn": "24492156310000000000001",
            "amount": 149.0,
            "currency": "USD",
            "transaction_date": "2026-11-03",
            "response_due_date": "2026-12-28",
            "customer_name": "Maya Fernandes",
            "customer_email": "maya.fernandes@example.com",
            "card_last4": "4242",
            "customer_id": "C-1001",
            "reason_code": "13.2",
            "card_network": "Visa",
            "merchant_name": "DriveSub Subscriptions Inc.",
        },
    ),
    "cb_mastercard_amount_mismatch.pdf": (
        DocumentType.CHARGEBACK_NOTIFICATION,
        {
            "transaction_id": "TXN-2026-110502",
            "amount": 189.0,
            "currency": "USD",
            "transaction_date": "2026-11-05",
            "response_due_date": "2026-12-30",
            "reason_code": "4853",
            "card_network": "Mastercard",
            "card_last4": "5454",
        },
    ),
    "pre_arb_wrong_transaction.pdf": (
        DocumentType.PRE_ARBITRATION,
        {
            "transaction_id": "TXN-2026-110904",
            "case_id": "PA-30215",
            "amount": 320.0,
            "customer_phone": "+1 415 555 0101",
            "card_last4": "4242",
        },
    ),
    "retrieval_identity_conflict.txt": (
        DocumentType.RETRIEVAL_REQUEST,
        {
            "transaction_id": "TXN-2026-111203",
            "case_id": "RR-55102",
            "amount": 62.5,
            "currency": "USD",
            "transaction_date": "2026-11-12",
            "response_due_date": "2026-12-24",
            "customer_email": "arjun.m.personal@example.org",
            "card_network": "Visa",
        },
    ),
    "complaint_email.txt": (
        DocumentType.CUSTOMER_COMPLAINT,
        {
            "transaction_id": None,
            "amount": 149.0,
            "currency": "USD",
            "transaction_date": "2026-11-05",
            "customer_email": "arjun.m.personal@example.org",
            "customer_phone": "+1 415 555 0112",
        },
    ),
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_mock_extractor_on_samples(name):
    expected_type, expected_fields = EXPECTED[name]
    result = extract(name)
    assert result.document_type == expected_type
    got = result.fields.model_dump()
    for key, value in expected_fields.items():
        assert got[key] == value, f"{name}: {key}"
    assert result.provider == "mock"


def test_evidence_points_at_source_text():
    result = extract("cb_visa_clean.pdf")
    assert "TXN-2026-110301" in result.evidence["transaction_id"]
    assert "13.2" in result.evidence["reason_code"]


def test_currency_inferred_from_symbol_is_noted():
    result = extract("complaint_email.txt")
    assert any("inferred" in n for n in result.notes)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("PRE-ARBITRATION notice\nCase ID: X1", DocumentType.PRE_ARBITRATION),
        ("Retrieval Request for transaction", DocumentType.RETRIEVAL_REQUEST),
        ("First Chargeback\nReason Code: 10.4", DocumentType.CHARGEBACK_NOTIFICATION),
        ("From: a@b.com\nSubject: help\nI want a chargeback", DocumentType.CUSTOMER_COMPLAINT),
        ("Quarterly newsletter", DocumentType.UNKNOWN),
    ],
)
def test_classify(text, expected):
    assert classify(text) == expected


def test_amex_reason_code_and_amount_formats():
    text = "Chargeback\nCard Network: American Express\nReason Code: c28\nAmount: £1,250.00\n"
    result = MockExtractor().extract(text)
    assert result.fields.card_network == "Amex"
    assert result.fields.reason_code == "C28"
    assert result.fields.amount == 1250.0
    assert result.fields.currency == "GBP"


def test_text_extraction_errors():
    with pytest.raises(UnsupportedDocument) as exc:
        extract_text("empty.txt", b"")
    assert exc.value.status_code == 400
    with pytest.raises(UnsupportedDocument):
        extract_text("data.xlsx", b"PK\x03\x04")
    with pytest.raises(UnsupportedDocument) as exc:
        extract_text("broken.pdf", b"%PDF-1.4 not really a pdf")
    assert exc.value.status_code == 422
