"""Pydantic models shared by the API, providers and validation."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, Field


class DocumentType(StrEnum):
    CHARGEBACK_NOTIFICATION = "chargeback_notification"
    RETRIEVAL_REQUEST = "retrieval_request"
    PRE_ARBITRATION = "pre_arbitration"
    CUSTOMER_COMPLAINT = "customer_complaint"
    UNKNOWN = "unknown"


class ExtractedFields(BaseModel):
    transaction_id: str | None = None
    case_id: str | None = None
    arn: str | None = None
    amount: float | None = None
    currency: str | None = None
    transaction_date: str | None = None  # ISO yyyy-mm-dd
    response_due_date: str | None = None  # ISO yyyy-mm-dd
    customer_name: str | None = None
    customer_email: str | None = None
    customer_phone: str | None = None
    card_last4: str | None = None
    customer_id: str | None = None
    reason_code: str | None = None
    card_network: str | None = None
    merchant_name: str | None = None


FIELD_NAMES: list[str] = list(ExtractedFields.model_fields)


class ExtractionResult(BaseModel):
    document_type: DocumentType = DocumentType.UNKNOWN
    fields: ExtractedFields = Field(default_factory=ExtractedFields)
    provider: str
    # field name -> the snippet of source text the value came from (traceability)
    evidence: dict[str, str] = Field(default_factory=dict)
    # notes from the extractor, e.g. "currency inferred from '$' symbol"
    notes: list[str] = Field(default_factory=list)


Severity = Literal["error", "warning", "info"]


class Flag(BaseModel):
    severity: Severity
    code: str
    message: str
    field: str | None = None


class IdentityResolution(BaseModel):
    matched_customer_ids: list[str] = Field(default_factory=list)
    match_reasons: list[str] = Field(default_factory=list)
    ledger_customer_id: str | None = None


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class AuditEvent(BaseModel):
    at: str = Field(default_factory=utcnow)
    actor: str
    action: str
    details: dict[str, Any] = Field(default_factory=dict)


ReviewStatus = Literal["pending_review", "approved", "rejected"]


class DocumentRecord(BaseModel):
    id: str
    filename: str
    uploaded_at: str = Field(default_factory=utcnow)
    text: str
    extraction: ExtractionResult
    flags: list[Flag]
    identity: IdentityResolution
    status: ReviewStatus = "pending_review"
    reviewed_fields: ExtractedFields | None = None
    reviewer: str | None = None
    review_note: str | None = None
    audit: list[AuditEvent] = Field(default_factory=list)

    @property
    def current_fields(self) -> ExtractedFields:
        return self.reviewed_fields or self.extraction.fields


class DocumentSummary(BaseModel):
    id: str
    filename: str
    uploaded_at: str
    document_type: DocumentType
    response_due_date: str | None
    amount: float | None
    currency: str | None
    status: ReviewStatus
    errors: int
    warnings: int


class ReviewRequest(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    decision: Literal["approve", "reject"]
    fields: ExtractedFields
    note: str | None = Field(default=None, max_length=2000)
