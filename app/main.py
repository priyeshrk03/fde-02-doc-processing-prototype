"""FastAPI app: upload a dispute document, extract and validate fields, review them as a human."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.providers import ExtractionProvider, ProviderError, get_provider
from app.reference import ReferenceData
from app.schemas import AuditEvent, DocumentRecord, DocumentSummary, ExtractedFields, ReviewRequest
from app.store import DocumentStore
from app.text_extraction import UnsupportedDocument, extract_text
from app.validation import validate

log = logging.getLogger("dispute_docs")
STATIC = Path(__file__).parent / "static"
MAX_UPLOAD_BYTES = 5 * 1024 * 1024


def _summary(rec: DocumentRecord) -> DocumentSummary:
    f = rec.current_fields
    return DocumentSummary(
        id=rec.id,
        filename=rec.filename,
        uploaded_at=rec.uploaded_at,
        document_type=rec.extraction.document_type,
        response_due_date=f.response_due_date,
        amount=f.amount,
        currency=f.currency,
        status=rec.status,
        errors=sum(1 for fl in rec.flags if fl.severity == "error"),
        warnings=sum(1 for fl in rec.flags if fl.severity == "warning"),
    )


def _diff(before: ExtractedFields, after: ExtractedFields) -> dict[str, dict]:
    b, a = before.model_dump(), after.model_dump()
    return {k: {"from": b[k], "to": a[k]} for k in b if b[k] != a[k]}


def create_app(
    provider: ExtractionProvider | None = None,
    reference: ReferenceData | None = None,
    today: Callable[[], date] = date.today,
) -> FastAPI:
    app = FastAPI(title="Dispute Document Processing Prototype", version="0.1.0")
    app.state.provider = provider or get_provider()
    app.state.reference = reference or ReferenceData.load()
    app.state.store = DocumentStore()
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC / "index.html")

    @app.get("/review/{doc_id}", include_in_schema=False)
    def review_page(doc_id: str) -> FileResponse:
        return FileResponse(STATIC / "review.html")

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "provider": app.state.provider.name}

    @app.post("/api/documents", status_code=201, response_model=DocumentRecord)
    async def upload(file: UploadFile = File(...)) -> DocumentRecord:
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "File too large (max 5 MB)")
        filename = file.filename or "upload"
        try:
            text = extract_text(filename, data)
        except UnsupportedDocument as exc:
            raise HTTPException(exc.status_code, str(exc)) from exc
        try:
            extraction = app.state.provider.extract(text)
        except ProviderError as exc:
            raise HTTPException(502, f"Extraction provider failed: {exc}") from exc
        flags, identity = validate(
            extraction.document_type, extraction.fields, app.state.reference, today(), extraction.notes
        )
        store: DocumentStore = app.state.store
        record = DocumentRecord(
            id=store.new_id(),
            filename=filename,
            text=text,
            extraction=extraction,
            flags=flags,
            identity=identity,
        )
        record.audit.append(
            AuditEvent(
                actor=f"system:{extraction.provider}",
                action="extracted",
                details={
                    "document_type": extraction.document_type.value,
                    "fields": extraction.fields.model_dump(exclude_none=True),
                    "flag_codes": [fl.code for fl in flags],
                },
            )
        )
        # log metadata only, never document text or PII (NFR-02)
        log.info("document %s extracted by %s with %d flags", record.id, extraction.provider, len(flags))
        return store.save(record)

    @app.get("/api/documents", response_model=list[DocumentSummary])
    def list_documents() -> list[DocumentSummary]:
        summaries = [_summary(r) for r in app.state.store.all()]
        # queue order: earliest response deadline first, documents without a deadline last (FR-09)
        return sorted(
            summaries, key=lambda s: (s.response_due_date is None, s.response_due_date or "", s.uploaded_at)
        )

    @app.get("/api/documents/{doc_id}", response_model=DocumentRecord)
    def get_document(doc_id: str) -> DocumentRecord:
        rec = app.state.store.get(doc_id)
        if rec is None:
            raise HTTPException(404, "Document not found")
        return rec

    @app.post("/api/documents/{doc_id}/review", response_model=DocumentRecord)
    def review(doc_id: str, body: ReviewRequest) -> DocumentRecord:
        rec: DocumentRecord | None = app.state.store.get(doc_id)
        if rec is None:
            raise HTTPException(404, "Document not found")
        changes = _diff(rec.current_fields, body.fields)
        flags, identity = validate(rec.extraction.document_type, body.fields, app.state.reference, today())
        rec.reviewed_fields = body.fields
        rec.flags, rec.identity = flags, identity
        rec.status = "approved" if body.decision == "approve" else "rejected"
        rec.reviewer, rec.review_note = body.reviewer, body.note
        if changes:
            rec.audit.append(AuditEvent(actor=body.reviewer, action="edited_fields", details=changes))
        rec.audit.append(
            AuditEvent(
                actor=body.reviewer,
                action=rec.status,
                details={"note": body.note, "open_flag_codes": [fl.code for fl in flags]},
            )
        )
        return app.state.store.save(rec)

    return app


app = create_app()
