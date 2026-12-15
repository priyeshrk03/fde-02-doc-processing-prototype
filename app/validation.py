"""Rule-based validation and cross-system checks (FR-04, FR-07, FR-08, NFR-03).

Every flag carries a code, a severity, a human-readable message and (where relevant) a field.
"""

from __future__ import annotations

import re
from datetime import date

from app.normalize import to_date
from app.reference import ReferenceData
from app.rules import load_rules
from app.schemas import DocumentType, ExtractedFields, Flag, IdentityResolution

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def _missing_field_flags(doc_type: DocumentType, f: ExtractedFields, rules: dict) -> list[Flag]:
    flags: list[Flag] = []
    for rule in rules["required_fields"].get(doc_type.value, []):
        alternatives = rule["any_of"]
        if not any(getattr(f, name) not in (None, "") for name in alternatives):
            label = " or ".join(alternatives)
            msg = f"Missing {label} (required for {doc_type.value.replace('_', ' ')})"
            if doc_type == DocumentType.CUSTOMER_COMPLAINT and "transaction_id" in alternatives:
                msg = "No transaction reference: the transaction must be matched manually"
            flags.append(
                Flag(severity=rule["severity"], code="MISSING_FIELD", field=alternatives[0], message=msg)
            )
    if doc_type == DocumentType.UNKNOWN:
        flags.append(
            Flag(
                severity="warning",
                code="UNKNOWN_DOCUMENT_TYPE",
                message="Could not classify the document type",
            )
        )
    return flags


def _format_flags(f: ExtractedFields, rules: dict, today: date) -> list[Flag]:
    flags: list[Flag] = []
    if f.currency and f.currency not in rules["currencies"]:
        flags.append(
            Flag(
                severity="error",
                code="INVALID_CURRENCY",
                field="currency",
                message=f"Currency '{f.currency}' is not a supported ISO 4217 code",
            )
        )
    if f.amount is not None:
        if f.amount <= 0:
            flags.append(
                Flag(
                    severity="error",
                    code="INVALID_AMOUNT",
                    field="amount",
                    message=f"Amount must be positive, got {f.amount}",
                )
            )
        elif f.amount > rules["max_amount"]:
            flags.append(
                Flag(
                    severity="warning",
                    code="UNUSUAL_AMOUNT",
                    field="amount",
                    message=f"Amount {f.amount} is above the review threshold {rules['max_amount']}",
                )
            )
    txn_date, due_date = to_date(f.transaction_date), to_date(f.response_due_date)
    for name, raw, parsed in (
        ("transaction_date", f.transaction_date, txn_date),
        ("response_due_date", f.response_due_date, due_date),
    ):
        if raw and parsed is None:
            flags.append(
                Flag(
                    severity="error",
                    code="INVALID_DATE",
                    field=name,
                    message=f"'{raw}' is not a valid ISO date (yyyy-mm-dd)",
                )
            )
    if txn_date and txn_date > today:
        flags.append(
            Flag(
                severity="error",
                code="FUTURE_TRANSACTION_DATE",
                field="transaction_date",
                message=f"Transaction date {txn_date} is in the future",
            )
        )
    if txn_date and due_date and due_date < txn_date:
        flags.append(
            Flag(
                severity="error",
                code="DUE_BEFORE_TRANSACTION",
                field="response_due_date",
                message="Response due date is before the transaction date",
            )
        )
    if due_date:
        days_left = (due_date - today).days
        if days_left < 0:
            flags.append(
                Flag(
                    severity="error",
                    code="DEADLINE_PASSED",
                    field="response_due_date",
                    message=f"Response deadline {due_date} has passed",
                )
            )
        elif days_left <= 3:
            flags.append(
                Flag(
                    severity="warning",
                    code="DEADLINE_SOON",
                    field="response_due_date",
                    message=f"Response due in {days_left} day(s)",
                )
            )
    if f.card_last4 and not re.fullmatch(r"\d{4}", f.card_last4):
        flags.append(
            Flag(
                severity="error",
                code="INVALID_CARD_LAST4",
                field="card_last4",
                message="Card last 4 must be exactly four digits",
            )
        )
    if f.customer_email and not EMAIL_RE.match(f.customer_email):
        flags.append(
            Flag(
                severity="error",
                code="INVALID_EMAIL",
                field="customer_email",
                message=f"'{f.customer_email}' is not a valid email address",
            )
        )
    if f.reason_code and f.card_network:
        codes = rules["reason_codes"].get(f.card_network)
        if codes is not None and f.reason_code not in codes:
            flags.append(
                Flag(
                    severity="error",
                    code="INVALID_REASON_CODE",
                    field="reason_code",
                    message=f"Reason code {f.reason_code} is not a known {f.card_network} code",
                )
            )
    return flags


def _identity(f: ExtractedFields, ref: ReferenceData) -> tuple[list[Flag], IdentityResolution]:
    """Resolve the customer across systems using strong identifiers (customer ID, email, phone).

    Card last 4 is treated as weak evidence: different customers can share it.
    """
    flags: list[Flag] = []
    hits: list[tuple[str, str, str]] = []  # (customer_id, reason, field)
    if f.customer_id:
        hits += [(c, r, "customer_id") for c, r in ref.find_by_customer_id(f.customer_id)]
    if f.customer_email:
        hits += [(c, r, "customer_email") for c, r in ref.find_by_email(f.customer_email)]
    if f.customer_phone:
        hits += [(c, r, "customer_phone") for c, r in ref.find_by_phone(f.customer_phone)]

    matched = sorted({c for c, _, _ in hits})
    resolution = IdentityResolution(
        matched_customer_ids=matched,
        match_reasons=[f"{c}: {field} matched {reason}" for c, reason, field in hits],
    )
    for c, reason, field in hits:
        if reason.startswith("alternate"):
            flags.append(
                Flag(
                    severity="info",
                    code="ALTERNATE_IDENTIFIER",
                    field=field,
                    message=f"{field} matched customer {c} via {reason}; confirm the link",
                )
            )
    has_identifier = any([f.customer_id, f.customer_email, f.customer_phone])
    if len(matched) > 1:
        detail = "; ".join(resolution.match_reasons)
        flags.append(
            Flag(
                severity="error",
                code="IDENTITY_CONFLICT",
                field="customer_email",
                message=f"Identifiers point to different customers ({', '.join(matched)}): {detail}",
            )
        )
    elif has_identifier and not matched:
        flags.append(
            Flag(
                severity="warning",
                code="UNKNOWN_CUSTOMER",
                message="No customer in the identity directory matches the document's identifiers",
            )
        )
    if matched and f.card_last4:
        cards = {card for c in matched for card in ref.cards_for(c)}
        if f.card_last4 not in cards:
            flags.append(
                Flag(
                    severity="warning",
                    code="CARD_NOT_ON_FILE",
                    field="card_last4",
                    message=f"Card ending {f.card_last4} is not on file for {', '.join(matched)}",
                )
            )

    if f.transaction_id:
        txn = ref.transactions.get(f.transaction_id)
        if txn is None:
            flags.append(
                Flag(
                    severity="warning",
                    code="TRANSACTION_NOT_FOUND",
                    field="transaction_id",
                    message=f"Transaction {f.transaction_id} was not found in the ledger",
                )
            )
        else:
            resolution.ledger_customer_id = txn["customer_id"]
            if f.amount is not None and abs(float(txn["amount"]) - f.amount) > 0.005:
                flags.append(
                    Flag(
                        severity="error",
                        code="AMOUNT_MISMATCH",
                        field="amount",
                        message=f"Document amount {f.amount:.2f} differs from ledger amount "
                        f"{float(txn['amount']):.2f} for {f.transaction_id}",
                    )
                )
            if f.currency and f.currency != txn["currency"]:
                flags.append(
                    Flag(
                        severity="error",
                        code="CURRENCY_MISMATCH",
                        field="currency",
                        message=f"Document currency {f.currency} differs from ledger "
                        f"currency {txn['currency']}",
                    )
                )
            if matched and txn["customer_id"] not in matched:
                flags.append(
                    Flag(
                        severity="error",
                        code="TRANSACTION_CUSTOMER_MISMATCH",
                        field="transaction_id",
                        message=f"Transaction {f.transaction_id} belongs to {txn['customer_id']} "
                        f"but the document identifies {', '.join(matched)}: "
                        "possible misattribution",
                    )
                )
    return flags, resolution


def validate(
    doc_type: DocumentType,
    fields: ExtractedFields,
    reference: ReferenceData,
    today: date,
    extractor_notes: list[str] | None = None,
) -> tuple[list[Flag], IdentityResolution]:
    rules = load_rules()
    flags = _missing_field_flags(doc_type, fields, rules)
    flags += _format_flags(fields, rules, today)
    identity_flags, resolution = _identity(fields, reference)
    flags += identity_flags
    flags += [Flag(severity="info", code="EXTRACTOR_NOTE", message=n) for n in extractor_notes or []]
    order = {"error": 0, "warning": 1, "info": 2}
    flags.sort(key=lambda fl: order[fl.severity])
    return flags, resolution
