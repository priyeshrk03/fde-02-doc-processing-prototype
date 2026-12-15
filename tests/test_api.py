from tests.conftest import upload


def codes(doc):
    return {f["code"] for f in doc["flags"]}


def test_health_reports_mock_provider(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "provider": "mock"}


def test_ui_pages_served(client):
    index = client.get("/")
    assert index.status_code == 200 and "Dispute Document Intake" in index.text
    review = client.get("/review/abc123")
    assert review.status_code == 200 and "Human review" in review.text
    assert client.get("/static/style.css").status_code == 200


def test_upload_pdf_extracts_and_validates(client):
    r = upload(client, "cb_visa_clean.pdf")
    assert r.status_code == 201
    doc = r.json()
    assert doc["extraction"]["document_type"] == "chargeback_notification"
    assert doc["extraction"]["fields"]["transaction_id"] == "TXN-2026-110301"
    assert doc["flags"] == []
    assert doc["status"] == "pending_review"
    assert doc["audit"][0]["action"] == "extracted"


def test_acceptance_flags_on_samples(client):
    assert "AMOUNT_MISMATCH" in codes(upload(client, "cb_mastercard_amount_mismatch.pdf").json())
    assert "TRANSACTION_CUSTOMER_MISMATCH" in codes(upload(client, "pre_arb_wrong_transaction.pdf").json())
    assert "IDENTITY_CONFLICT" in codes(upload(client, "retrieval_identity_conflict.txt").json())
    complaint = upload(client, "complaint_email.txt").json()
    assert complaint["extraction"]["document_type"] == "customer_complaint"
    assert "MISSING_FIELD" in codes(complaint)


def test_queue_sorted_by_due_date(client):
    for name in [
        "complaint_email.txt",
        "cb_visa_clean.pdf",
        "pre_arb_wrong_transaction.pdf",
        "cb_mastercard_amount_mismatch.pdf",
    ]:
        assert upload(client, name).status_code == 201
    rows = client.get("/api/documents").json()
    assert [r["response_due_date"] for r in rows] == ["2026-12-22", "2026-12-28", "2026-12-30", None]
    assert rows[0]["errors"] == 1


def test_review_edit_and_approve_records_audit(client):
    doc = upload(client, "cb_mastercard_amount_mismatch.pdf").json()
    fields = dict(doc["extraction"]["fields"], amount=149.0)  # reviewer corrects the amount
    r = client.post(
        f"/api/documents/{doc['id']}/review",
        json={"reviewer": "analyst.a", "decision": "approve", "fields": fields, "note": "typo on notice"},
    )
    assert r.status_code == 200
    reviewed = r.json()
    assert reviewed["status"] == "approved"
    assert reviewed["reviewed_fields"]["amount"] == 149.0
    assert "AMOUNT_MISMATCH" not in codes(reviewed)  # validation re-runs on corrected fields
    actions = [a["action"] for a in reviewed["audit"]]
    assert actions == ["extracted", "edited_fields", "approved"]
    assert reviewed["audit"][1]["details"] == {"amount": {"from": 189.0, "to": 149.0}}
    # the original extraction is preserved for audit
    assert reviewed["extraction"]["fields"]["amount"] == 189.0
    assert client.get(f"/api/documents/{doc['id']}").json()["status"] == "approved"


def test_review_reject_without_changes(client):
    doc = upload(client, "retrieval_identity_conflict.txt").json()
    r = client.post(
        f"/api/documents/{doc['id']}/review",
        json={"reviewer": "lead.b", "decision": "reject", "fields": doc["extraction"]["fields"]},
    )
    body = r.json()
    assert body["status"] == "rejected"
    assert [a["action"] for a in body["audit"]] == ["extracted", "rejected"]


def test_review_validation_errors(client):
    doc = upload(client, "cb_visa_clean.pdf").json()
    r = client.post(
        f"/api/documents/{doc['id']}/review", json={"reviewer": "", "decision": "maybe", "fields": {}}
    )
    assert r.status_code == 422
    assert (
        client.post(
            "/api/documents/nope/review", json={"reviewer": "x", "decision": "approve", "fields": {}}
        ).status_code
        == 404
    )


def test_unknown_document_404(client):
    assert client.get("/api/documents/does-not-exist").status_code == 404


def test_upload_errors(client):
    assert client.post("/api/documents", files={"file": ("empty.txt", b"")}).status_code == 400
    assert client.post("/api/documents", files={"file": ("sheet.xlsx", b"PK\x03\x04")}).status_code == 415
    r = client.post("/api/documents", files={"file": ("scan.png", b"\x89PNG\r\n\x1a\n")})
    assert r.status_code in (415, 422)  # 415 when OCR extras are not installed


def test_provider_failure_returns_502(reference):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.providers.base import ExtractionProvider, ProviderError

    class Broken(ExtractionProvider):
        name = "broken"

        def extract(self, text):
            raise ProviderError("boom")

    c = TestClient(create_app(provider=Broken(), reference=reference))
    r = c.post("/api/documents", files={"file": ("a.txt", b"Chargeback notice")})
    assert r.status_code == 502
