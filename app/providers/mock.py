"""Deterministic local extractor (regex + heuristics). The default provider: no keys, no network."""

from __future__ import annotations

import re

from app.normalize import CURRENCY_SYMBOLS, normalize_currency, normalize_network, parse_amount, parse_date
from app.providers.base import ExtractionProvider
from app.schemas import DocumentType, ExtractedFields, ExtractionResult

H = r"[ \t]*"  # horizontal whitespace only, so values never run across lines
SEP = H + r"[:#]?" + H

DATE_TOKEN = (
    r"(\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]{2,8}\.?\s+\d{4}"
    r"|[A-Z][a-z]{2,8}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})"
)

PATTERNS: dict[str, list[str]] = {
    "transaction_id": [
        r"(?:Transaction|Txn)"
        + H
        + r"(?:ID|Id|Reference|Ref\.?|Number|No\.?)"
        + SEP
        + r"([A-Z0-9][A-Z0-9\-_]{5,})",
    ],
    "case_id": [
        r"(?:Case|Dispute)"
        + H
        + r"(?:ID|Id|Number|No\.?|Reference|Ref\.?)"
        + SEP
        + r"([A-Z0-9][A-Z0-9\-]{3,})",
    ],
    "arn": [
        r"(?:ARN|Acquirer Reference Number)" + SEP + r"(\d[\d ]{21,30}\d)",
    ],
    "customer_id": [
        r"(?:Customer|Subscriber|Account)"
        + H
        + r"(?:ID|Id|No\.?|Number)"
        + SEP
        + r"([A-Z0-9][A-Z0-9\-]{3,})",
    ],
    "customer_name": [
        r"(?:Cardholder|Customer)"
        + H
        + r"Name"
        + SEP
        + r"([A-Z][A-Za-z'\-]+(?:[ \t]+[A-Z][A-Za-z'\-]+){0,3})",
    ],
    "customer_email": [
        r"(?:Cardholder|Customer)?"
        + H
        + r"E-?mail(?:"
        + H
        + r"Address)?"
        + SEP
        + r"([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})",
        r"^From:[^\n<]*<?([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})>?",
    ],
    "customer_phone": [
        r"(?:Cardholder|Customer)?"
        + H
        + r"(?:Phone|Mobile|Tel\.?)(?:"
        + H
        + r"Number)?"
        + SEP
        + r"(\+?\d[\d \-().]{7,}\d)",
        r"(?:phone|mobile)(?:" + H + r"number)?" + H + r"is" + H + r"(\+?\d[\d \-().]{7,}\d)",
    ],
    "card_last4": [
        r"(?:ending|ends)" + H + r"in" + H + r"(\d{4})\b",
        r"Card(?:" + H + r"Number)?" + SEP + r"(?:[Xx*]{4}[ \-]?){1,3}(\d{4})\b",
        r"Last" + H + r"4(?:" + H + r"digits)?" + SEP + r"(\d{4})\b",
    ],
    "reason_code": [
        r"Reason" + H + r"Code" + SEP + r"([A-Z]?\d{1,4}(?:\.\d{1,2})?)\b",
    ],
    "card_network": [
        r"(?:Card"
        + H
        + r")?(?:Network|Scheme|Brand)"
        + SEP
        + r"(Visa|Mastercard|American Express|Amex|Discover)",
    ],
    "merchant_name": [
        r"Merchant(?:" + H + r"Name)?" + H + r":" + H + r"([^\n]+)",
    ],
    "transaction_date": [
        r"(?:Transaction|Purchase|Charge)" + H + r"Date" + SEP + DATE_TOKEN,
        r"Date" + H + r"of" + H + r"(?:Transaction|Purchase|Charge)" + SEP + DATE_TOKEN,
    ],
    "response_due_date": [
        r"(?:Response"
        + H
        + r"Due(?:"
        + H
        + r"Date)?|Respond"
        + H
        + r"By|Due"
        + H
        + r"Date|Reply"
        + H
        + r"By)"
        + SEP
        + DATE_TOKEN,
    ],
}
AMOUNT_LABELLED = re.compile(
    r"(?:Disputed"
    + H
    + r")?(?:Amount|Total)(?:"
    + H
    + r"Disputed)?"
    + SEP
    + r"(?:([A-Z]{3})"
    + H
    + r")?([$£€₹])?"
    + H
    + r"(\d[\d,]*(?:\.\d{1,2})?)(?:"
    + H
    + r"([A-Z]{3}))?",
    re.IGNORECASE,
)
AMOUNT_SYMBOL = re.compile(r"([$£€₹])" + H + r"(\d[\d,]*\.\d{2})")
NETWORK_WORD = re.compile(r"\b(Visa|Mastercard|American Express|Amex)\b", re.IGNORECASE)
ANY_DATE = re.compile(DATE_TOKEN)

CLASSIFIERS: list[tuple[DocumentType, list[str]]] = [
    (DocumentType.PRE_ARBITRATION, [r"pre-?\s?arbitration", r"arbitration case"]),
    (
        DocumentType.RETRIEVAL_REQUEST,
        [r"retrieval request", r"request for (?:copy|information)", r"copy request"],
    ),
    (
        DocumentType.CHARGEBACK_NOTIFICATION,
        [r"chargeback", r"dispute notification", r"notification of dispute"],
    ),
    (
        DocumentType.CUSTOMER_COMPLAINT,
        [r"^subject:", r"^from:", r"\bi was charged\b", r"\bplease refund\b", r"\bcomplain"],
    ),
]


def classify(text: str) -> DocumentType:
    """Keyword classification with precedence: pre-arb > retrieval > chargeback > complaint."""
    lowered = text.lower()
    scores = {
        doc_type: sum(1 for p in pats if re.search(p, lowered, re.MULTILINE))
        for doc_type, pats in CLASSIFIERS
    }
    looks_like_email = bool(re.search(r"^(?:from|subject):", lowered, re.MULTILINE))
    for doc_type, _ in CLASSIFIERS:
        if scores[doc_type] == 0:
            continue
        # a customer's email that merely mentions the word "chargeback" is still a complaint
        if (
            doc_type == DocumentType.CHARGEBACK_NOTIFICATION
            and looks_like_email
            and "reason code" not in lowered
        ):
            return DocumentType.CUSTOMER_COMPLAINT
        return doc_type
    return DocumentType.UNKNOWN


class MockExtractor(ExtractionProvider):
    name = "mock"

    def extract(self, text: str) -> ExtractionResult:
        values: dict = {}
        evidence: dict[str, str] = {}
        notes: list[str] = []
        for field, patterns in PATTERNS.items():
            for pat in patterns:
                m = re.search(pat, text, re.IGNORECASE | re.MULTILINE)
                if m:
                    values[field] = m.group(1).strip()
                    evidence[field] = m.group(0).strip()[:200]
                    break

        if "arn" in values:
            values["arn"] = re.sub(r"\s", "", values["arn"])
        if "customer_phone" in values:
            values["customer_phone"] = re.sub(r"\s+", " ", values["customer_phone"])
        for key in ("transaction_date", "response_due_date"):
            if key in values:
                values[key] = parse_date(values[key]) or values[key]
        if "transaction_date" not in values:
            m = ANY_DATE.search(text)
            if m and parse_date(m.group(1)):
                values["transaction_date"] = parse_date(m.group(1))
                evidence["transaction_date"] = m.group(0)
                notes.append("transaction_date taken from the first date in the text (no labelled date)")

        m = AMOUNT_LABELLED.search(text)
        if m:
            code_before, symbol, number, code_after = m.groups()
            values["amount"] = parse_amount(number)
            currency = code_before or code_after or symbol
            if currency:
                values["currency"] = normalize_currency(currency)
            evidence["amount"] = m.group(0).strip()
        else:
            m = AMOUNT_SYMBOL.search(text)
            if m:
                values["amount"] = parse_amount(m.group(2))
                values["currency"] = CURRENCY_SYMBOLS[m.group(1)]
                evidence["amount"] = m.group(0)
                notes.append(f"currency inferred as {values['currency']} from the '{m.group(1)}' symbol")
        if values.get("currency") is None:
            values.pop("currency", None)

        if "card_network" not in values:
            m = NETWORK_WORD.search(text)
            if m:
                values["card_network"] = m.group(1)
                evidence["card_network"] = m.group(0)
        if "card_network" in values:
            values["card_network"] = normalize_network(values["card_network"])
        if "reason_code" in values:
            values["reason_code"] = values["reason_code"].upper()

        return ExtractionResult(
            document_type=classify(text),
            fields=ExtractedFields(**values),
            provider=self.name,
            evidence=evidence,
            notes=notes,
        )
