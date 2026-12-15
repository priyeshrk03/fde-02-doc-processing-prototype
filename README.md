# FDE-02 · Rapid Prototype: AI-Assisted Dispute Document Processing

> Part of **Priyesh Singh's Forward Deployed Engineer (FDE) learning portfolio**, project **2 of 7**.
> Portfolio index: https://github.com/priyeshrk03/fde-portfolio
>
> Scoped from the course: Build a Document Review App in 3 Hours (FastAPI, LLMs, React, Azure) (https://www.youtube.com/watch?v=YYeZh6Hac9E)
> by Dave Ebbelaar.
>
> I used the course only to scope the work. No course code is copied; this implementation is my own.

A working prototype built from the client brief produced in
[project 1 (customer discovery)](https://github.com/priyeshrk03/fde-01-customer-discovery/blob/main/docs/client-brief.md).
Upload a payment-dispute document (a chargeback notice, retrieval request, pre-arbitration notice
or customer complaint email) and the app:

1. extracts structured fields: transaction ID, case ID, ARN, amount, currency, dates, customer
   identifiers, reason code, card network and merchant
2. classifies the document type
3. flags missing fields and inconsistencies: invalid currency, bad dates, deadlines, reason codes
   that don't belong to the network
4. **cross-checks a sample transaction ledger and a cross-system identity directory**, flagging
   amount/currency mismatches, conflicting identities and *transactions pinned to the wrong customer*
5. puts the result in a **human review** screen, where an analyst edits fields and approves or
   rejects, with an audit trail

> **ILLUSTRATIVE data only.** The merchant (DriveSub), customers, emails, phones, IDs, amounts,
> the ledger and the identity directory in `samples/` are all synthetic. No accuracy or latency
> figures are claimed: none have been measured on real documents.

## The problem

A subscription merchant's customer looks different in each system: billing email, personal email
in ticketing, a household member's phone in comms, card last 4 at the processor. Analysts retype
fields from dispute documents and match them to transactions by hand, so disputes sometimes get
**pinned to the wrong transaction or customer**. This prototype targets the intake step: extract,
validate, cross-check, and let a human confirm.

## Architecture

```mermaid
flowchart LR
    U[Analyst browser<br/>index.html / review.html] -->|upload PDF / txt / image| API[FastAPI app]
    API --> TX[Text extraction<br/>pypdf / utf-8 / optional OCR]
    TX --> P{Provider<br/>LLM_PROVIDER}
    P -->|default| M[Mock extractor<br/>regex + heuristics, no network]
    P --> A[Anthropic Claude adapter]
    P --> G[Google Gemini adapter]
    P --> O[OpenAI adapter]
    M --> V[Validation rules<br/>app/data/rules.json]
    A --> V
    G --> V
    O --> V
    V --> X[Cross-checks<br/>ledger + identity directory]
    X --> S[(In-memory store<br/>record + flags + audit)]
    S --> U
    U -->|edit fields, approve / reject| API
    API -->|re-validate, audit diff| S
```

### Flags the app raises

| Code | Meaning |
|---|---|
| `MISSING_FIELD` | A field required for this document type is missing (rules per type in `rules.json`) |
| `INVALID_CURRENCY` / `INVALID_AMOUNT` / `INVALID_DATE` / `INVALID_EMAIL` / `INVALID_CARD_LAST4` | Format problems |
| `INVALID_REASON_CODE` | Reason code isn't valid for the card network (subset table) |
| `FUTURE_TRANSACTION_DATE` / `DUE_BEFORE_TRANSACTION` / `DEADLINE_PASSED` / `DEADLINE_SOON` | Date logic |
| `TRANSACTION_NOT_FOUND` / `AMOUNT_MISMATCH` / `CURRENCY_MISMATCH` | Ledger cross-check |
| `IDENTITY_CONFLICT` | Customer ID, email and phone resolve to different customers |
| `TRANSACTION_CUSTOMER_MISMATCH` | The transaction belongs to a different customer than the document identifies (possible misattribution) |
| `CARD_NOT_ON_FILE` / `UNKNOWN_CUSTOMER` / `ALTERNATE_IDENTIFIER` | Identity hints (card last 4 is treated as weak evidence) |

### Samples (all ILLUSTRATIVE)

| File | What it shows |
|---|---|
| `samples/cb_visa_clean.pdf` | Clean Visa chargeback with no flags |
| `samples/cb_mastercard_amount_mismatch.pdf` | Document amount 189.00 vs ledger 149.00, raising `AMOUNT_MISMATCH` |
| `samples/pre_arb_wrong_transaction.pdf` | Maya's identifiers on Tom's transaction, raising `TRANSACTION_CUSTOMER_MISMATCH` |
| `samples/retrieval_identity_conflict.txt` | Email from one customer and phone from another, raising `IDENTITY_CONFLICT` |
| `samples/complaint_email.txt` | Customer complaint with no transaction reference, matched through a ticketing alias |

Regenerate them with `python samples/generate_samples.py`.

## How to run

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload          # open http://127.0.0.1:8000, then upload a file from samples/
pytest -q                              # tests (no API keys or network needed)
ruff check .
```

### Choosing an LLM provider

The default `LLM_PROVIDER=mock` needs no keys and makes no network calls. To try a hosted model,
set environment variables (see `.env.example`; never commit real keys):

| `LLM_PROVIDER` | Key variable | Model variable (default) |
|---|---|---|
| `mock` (default) | none | n/a |
| `anthropic` | `ANTHROPIC_API_KEY` | `ANTHROPIC_MODEL` (`claude-3-5-haiku-latest`) |
| `gemini` | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `GEMINI_MODEL` (`gemini-2.0-flash`) |
| `openai` | `OPENAI_API_KEY` | `OPENAI_MODEL` (`gpt-4o-mini`) |

Model names change over time. Set the model variable to a current model for your account.

### API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status and active provider |
| POST | `/api/documents` | Upload a file (multipart `file`); returns extraction, flags, identity and audit |
| GET | `/api/documents` | Review queue, earliest response deadline first |
| GET | `/api/documents/{id}` | Full record |
| POST | `/api/documents/{id}/review` | `{reviewer, decision: approve/reject, fields, note}`; re-validates and records an audit diff |

Interactive docs are at `/docs`.

## Design decisions

- **Deterministic mock extractor as the default.** It runs anywhere, makes tests reproducible and
  keeps documents local, which matters for PII (NFR-01 and NFR-02 in the brief).
- **Thin HTTP adapters instead of vendor SDKs.** There are fewer dependencies, the three adapters
  share one prompt and one JSON parser/normalizer, and they're unit-tested with
  `httpx.MockTransport`.
- **Validation sits outside the LLM.** Whatever provider extracts the fields, the same
  deterministic rules and cross-checks run afterwards. A model can't silently "approve" its own
  output.
- **Rules as data.** Required fields per document type, the currencies and the reason-code tables
  live in `app/data/rules.json` (NFR-06).
- **Card last 4 is weak evidence.** Customers can share it (C-1001 and C-1004 both have 4242 in the
  samples), so identity conflicts are only raised on customer ID, email and phone.
- **Human in the loop.** Nothing is final until a reviewer approves. Edits are diffed into the audit
  trail, the original extraction is kept, and validation re-runs on the corrected fields.
- **No PII in logs.** Logs carry document IDs and counts only, and provider errors never echo
  response bodies.

## Limitations

- **The LLM adapters are unit-tested against mocked HTTP responses only.** They haven't been run
  against the live Anthropic, Gemini or OpenAI APIs in this repo, and their extraction quality
  hasn't been measured.
- The mock extractor relies on labelled fields ("Transaction ID: …"). Unusual layouts, tables or
  free-form prose will be missed, and it's tuned to the synthetic samples.
- Image upload needs the optional `pytesseract` + `Pillow` packages and the tesseract binary.
  Without them, images return HTTP 415. Scanned PDFs without a text layer aren't supported.
- Dates are parsed only in unambiguous formats (ISO, "5 Nov 2026", "November 5, 2026").
  `dd/mm` vs `mm/dd` is deliberately not guessed.
- Storage is in memory, and there's no authentication or multi-user support. It's a prototype, not
  production.
- Reason-code tables are a simplified subset. Check them against current card-network rules.
- Candidate-transaction suggestions (FR-10), the refund check (FR-11) and outcome capture (FR-12)
  are out of scope, per the brief.
