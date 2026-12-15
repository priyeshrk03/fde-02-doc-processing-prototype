import pytest

from app.schemas import DocumentType, ExtractedFields
from app.validation import validate
from tests.conftest import TODAY

CB = DocumentType.CHARGEBACK_NOTIFICATION


def good(**overrides) -> ExtractedFields:
    base = dict(
        transaction_id="TXN-2026-110301",
        case_id="CB-1",
        amount=149.0,
        currency="USD",
        transaction_date="2026-11-03",
        response_due_date="2026-12-28",
        customer_email="maya.fernandes@example.com",
        card_last4="4242",
        reason_code="13.2",
        card_network="Visa",
    )
    base.update(overrides)
    return ExtractedFields(**base)


def codes(flags):
    return {f.code for f in flags}


def test_clean_document_has_no_flags(reference):
    flags, identity = validate(CB, good(), reference, TODAY)
    assert flags == []
    assert identity.matched_customer_ids == ["C-1001"]
    assert identity.ledger_customer_id == "C-1001"


def test_missing_required_fields(reference):
    flags, _ = validate(CB, ExtractedFields(), reference, TODAY)
    missing = {f.field for f in flags if f.code == "MISSING_FIELD"}
    assert {"transaction_id", "case_id", "amount", "currency", "reason_code", "response_due_date"} <= missing
    assert all(f.message for f in flags)


def test_arn_satisfies_transaction_reference(reference):
    flags, _ = validate(CB, good(transaction_id=None, arn="24492156310000000000001"), reference, TODAY)
    assert "MISSING_FIELD" not in codes(flags)


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"currency": "XYZ"}, "INVALID_CURRENCY"),
        ({"amount": -5.0}, "INVALID_AMOUNT"),
        ({"transaction_date": "2026-13-45"}, "INVALID_DATE"),
        ({"transaction_date": "2027-01-10", "response_due_date": "2027-02-01"}, "FUTURE_TRANSACTION_DATE"),
        ({"response_due_date": "2026-11-01"}, "DUE_BEFORE_TRANSACTION"),
        ({"response_due_date": "2026-12-10"}, "DEADLINE_PASSED"),
        ({"response_due_date": "2026-12-17"}, "DEADLINE_SOON"),
        ({"card_last4": "42a2"}, "INVALID_CARD_LAST4"),
        ({"customer_email": "not-an-email"}, "INVALID_EMAIL"),
        ({"reason_code": "4853"}, "INVALID_REASON_CODE"),
        ({"amount": 150.0}, "AMOUNT_MISMATCH"),
        ({"currency": "EUR"}, "CURRENCY_MISMATCH"),
        ({"transaction_id": "TXN-DOES-NOT-EXIST"}, "TRANSACTION_NOT_FOUND"),
        ({"card_last4": "9999"}, "CARD_NOT_ON_FILE"),
        ({"customer_email": "nobody@example.com"}, "UNKNOWN_CUSTOMER"),
    ],
)
def test_individual_rules(reference, overrides, code):
    flags, _ = validate(CB, good(**overrides), reference, TODAY)
    assert code in codes(flags)


def test_identity_conflict_across_systems(reference):
    # email belongs to C-1002 (ticketing alias), phone belongs to C-1003 (comms)
    fields = good(
        customer_email="arjun.m.personal@example.org",
        customer_phone="+1 (415) 555-0103",
        transaction_id="TXN-2026-111203",
        amount=62.5,
        card_last4="1881",
    )
    flags, identity = validate(DocumentType.RETRIEVAL_REQUEST, fields, reference, TODAY)
    assert "IDENTITY_CONFLICT" in codes(flags)
    assert identity.matched_customer_ids == ["C-1002", "C-1003"]


def test_transaction_pinned_to_wrong_customer(reference):
    fields = good(transaction_id="TXN-2026-110904", amount=320.0)  # Tom's damage fee, Maya's identifiers
    flags, identity = validate(DocumentType.PRE_ARBITRATION, fields, reference, TODAY)
    assert "TRANSACTION_CUSTOMER_MISMATCH" in codes(flags)
    assert identity.ledger_customer_id == "C-1004"


def test_shared_card_last4_alone_does_not_cause_conflict(reference):
    # 4242 is on file for both C-1001 and C-1004; card last 4 is treated as weak evidence
    flags, identity = validate(CB, good(customer_email=None, customer_id="C-1001"), reference, TODAY)
    assert "IDENTITY_CONFLICT" not in codes(flags)
    assert identity.matched_customer_ids == ["C-1001"]


def test_complaint_without_transaction_reference(reference):
    fields = ExtractedFields(customer_email="arjun.m.personal@example.org", amount=149.0, currency="USD")
    flags, identity = validate(DocumentType.CUSTOMER_COMPLAINT, fields, reference, TODAY)
    missing = [f for f in flags if f.code == "MISSING_FIELD"]
    assert len(missing) == 1 and missing[0].severity == "warning"
    assert "matched manually" in missing[0].message
    assert "ALTERNATE_IDENTIFIER" in codes(flags)
    assert identity.matched_customer_ids == ["C-1002"]


def test_flags_sorted_by_severity(reference):
    fields = good(customer_email="arjun.m.personal@example.org", amount=1.0)
    flags, _ = validate(CB, fields, reference, TODAY, ["note"])
    order = [f.severity for f in flags]
    assert order == sorted(order, key=["error", "warning", "info"].index)
