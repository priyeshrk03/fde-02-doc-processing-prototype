"""Provider interface and the shared LLM prompt / response parsing."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod

import httpx

from app.normalize import normalize_currency, normalize_network, parse_amount, parse_date
from app.schemas import FIELD_NAMES, DocumentType, ExtractedFields, ExtractionResult


class ProviderError(Exception):
    """The provider failed at runtime (network error, bad response)."""


class ProviderConfigError(Exception):
    """The provider is misconfigured (unknown name, missing API key)."""


class ExtractionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def extract(self, text: str) -> ExtractionResult:
        """Classify the document and extract structured fields from its text."""


MAX_CHARS = 20_000
FENCE = "\x60\x60\x60"

SYSTEM_PROMPT = (
    "You extract structured data from payment-dispute documents (chargeback notifications, retrieval "
    "requests, pre-arbitration notices, customer complaint emails). Reply with a single JSON object "
    "and nothing else. Use null for anything not stated in the document; never guess."
)


def build_prompt(text: str) -> str:
    types = ", ".join(t.value for t in DocumentType)
    keys = ", ".join(FIELD_NAMES)
    return (
        "Return JSON with keys: document_type (one of: "
        + types
        + "), fields (object with keys: "
        + keys
        + "), evidence (object mapping field name to the exact source snippet). Dates as YYYY-MM-DD, "
        "amount as a number, currency as an ISO 4217 code, card_last4 as 4 digits.\n\n"
        "Document:\n<<<\n" + text[:MAX_CHARS] + "\n>>>"
    )


def _strip_fences(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith(FENCE):
        raw = re.sub(r"^" + FENCE + r"[a-zA-Z]*\s*", "", raw)
        raw = re.sub(FENCE + r"\s*$", "", raw)
    return raw.strip()


def parse_llm_json(raw: str, provider: str) -> ExtractionResult:
    """Parse and normalize an LLM's JSON reply into an ExtractionResult."""
    cleaned = _strip_fences(raw)
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ProviderError(f"{provider}: response was not JSON") from None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ProviderError(f"{provider}: response was not valid JSON") from exc
    if not isinstance(data, dict):
        raise ProviderError(f"{provider}: expected a JSON object")

    try:
        doc_type = DocumentType(str(data.get("document_type", "unknown")).lower())
    except ValueError:
        doc_type = DocumentType.UNKNOWN

    raw_fields = data.get("fields") or {}
    if not isinstance(raw_fields, dict):
        raw_fields = {}
    values: dict = {}
    for key in FIELD_NAMES:
        val = raw_fields.get(key)
        if val in (None, "", "null"):
            continue
        if key == "amount":
            val = parse_amount(val)
        elif key == "currency":
            val = normalize_currency(str(val))
        elif key in {"transaction_date", "response_due_date"}:
            val = parse_date(str(val)) or str(val)
        elif key == "card_network":
            val = normalize_network(str(val))
        elif key == "card_last4":
            val = re.sub(r"\D", "", str(val))[-4:] or None
        else:
            val = str(val).strip()
        if val is not None:
            values[key] = val
    evidence = data.get("evidence") if isinstance(data.get("evidence"), dict) else {}
    evidence = {k: str(v)[:300] for k, v in evidence.items() if k in FIELD_NAMES and v}
    return ExtractionResult(
        document_type=doc_type, fields=ExtractedFields(**values), provider=provider, evidence=evidence
    )


class LLMProvider(ExtractionProvider):
    """Base class for HTTP LLM adapters. Subclasses implement _complete()."""

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None, timeout: float = 60.0):
        self.api_key = api_key
        self.model = model
        self.client = client or httpx.Client(timeout=timeout)

    @abstractmethod
    def _complete(self, system: str, prompt: str) -> str:
        """Send the prompt and return the model's text reply."""

    def _post(self, url: str, headers: dict, payload: dict) -> dict:
        try:
            resp = self.client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.name}: request failed ({exc.__class__.__name__})") from exc
        if resp.status_code >= 400:
            # do not echo the body: it may contain document content
            raise ProviderError(f"{self.name}: API returned HTTP {resp.status_code}")
        return resp.json()

    def extract(self, text: str) -> ExtractionResult:
        raw = self._complete(SYSTEM_PROMPT, build_prompt(text))
        result = parse_llm_json(raw, provider=f"{self.name}:{self.model}")
        return result
