import json

import httpx
import pytest

from app.providers import ProviderConfigError, ProviderError, get_provider
from app.providers.anthropic_provider import AnthropicProvider
from app.providers.base import parse_llm_json
from app.providers.gemini_provider import GeminiProvider
from app.providers.mock import MockExtractor
from app.providers.openai_provider import OpenAIProvider
from app.schemas import DocumentType

LLM_JSON = {
    "document_type": "chargeback_notification",
    "fields": {
        "transaction_id": "TXN-1",
        "amount": "1,234.50",
        "currency": "usd",
        "transaction_date": "3 Nov 2026",
        "card_network": "mastercard",
        "card_last4": "**** 5454",
        "unexpected_key": "ignored",
    },
    "evidence": {"transaction_id": "Transaction ID: TXN-1"},
}


def test_factory_defaults_to_mock():
    assert isinstance(get_provider({}), MockExtractor)
    assert isinstance(get_provider({"LLM_PROVIDER": "local"}), MockExtractor)


@pytest.mark.parametrize(
    "env,cls",
    [
        ({"LLM_PROVIDER": "anthropic", "ANTHROPIC_API_KEY": "k"}, AnthropicProvider),
        ({"LLM_PROVIDER": "gemini", "GOOGLE_API_KEY": "k"}, GeminiProvider),
        ({"LLM_PROVIDER": "OpenAI", "OPENAI_API_KEY": "k", "OPENAI_MODEL": "my-model"}, OpenAIProvider),
    ],
)
def test_factory_builds_llm_providers(env, cls):
    provider = get_provider(env)
    assert isinstance(provider, cls)
    if "OPENAI_MODEL" in env:
        assert provider.model == "my-model"


def test_factory_errors():
    with pytest.raises(ProviderConfigError, match="needs an API key"):
        get_provider({"LLM_PROVIDER": "openai"})
    with pytest.raises(ProviderConfigError, match="Unknown LLM_PROVIDER"):
        get_provider({"LLM_PROVIDER": "llama-on-a-toaster"})


def test_parse_llm_json_normalizes_and_strips_fences():
    fence = "\x60\x60\x60"
    raw = fence + "json\n" + json.dumps(LLM_JSON) + "\n" + fence
    result = parse_llm_json(raw, provider="test")
    f = result.fields
    assert result.document_type == DocumentType.CHARGEBACK_NOTIFICATION
    assert (f.transaction_id, f.amount, f.currency, f.transaction_date, f.card_network, f.card_last4) == (
        "TXN-1",
        1234.5,
        "USD",
        "2026-11-03",
        "Mastercard",
        "5454",
    )
    assert result.evidence == {"transaction_id": "Transaction ID: TXN-1"}


def test_parse_llm_json_handles_bad_output():
    assert (
        parse_llm_json('Sure! {"document_type": "weird", "fields": null}', "t").document_type
        == DocumentType.UNKNOWN
    )
    with pytest.raises(ProviderError):
        parse_llm_json("I cannot help with that", "t")


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_anthropic_adapter_request_and_parse():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["headers"], seen["body"] = (
            str(request.url),
            request.headers,
            json.loads(request.content),
        )
        return httpx.Response(200, json={"content": [{"type": "text", "text": json.dumps(LLM_JSON)}]})

    p = AnthropicProvider(api_key="secret-a", model="claude-test", client=_client(handler))
    result = p.extract("Chargeback for TXN-1")
    assert seen["url"] == "https://api.anthropic.com/v1/messages"
    assert seen["headers"]["x-api-key"] == "secret-a"
    assert seen["body"]["model"] == "claude-test"
    assert "TXN-1" in seen["body"]["messages"][0]["content"]
    assert result.fields.transaction_id == "TXN-1"
    assert result.provider == "anthropic:claude-test"


def test_gemini_adapter_keeps_key_out_of_url():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"], seen["headers"] = str(request.url), request.headers
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(LLM_JSON)}]}}]}
        return httpx.Response(200, json=body)

    p = GeminiProvider(api_key="secret-g", model="gemini-test", client=_client(handler))
    assert p.extract("doc").fields.amount == 1234.5
    assert seen["url"].endswith("/models/gemini-test:generateContent")
    assert "secret-g" not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == "secret-g"


def test_openai_adapter_request_and_parse():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["headers"], seen["body"] = request.headers, json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(LLM_JSON)}}]})

    p = OpenAIProvider(api_key="secret-o", model="gpt-test", client=_client(handler))
    assert p.extract("doc").document_type == DocumentType.CHARGEBACK_NOTIFICATION
    assert seen["headers"]["authorization"] == "Bearer secret-o"
    assert seen["body"]["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("cls", [AnthropicProvider, GeminiProvider, OpenAIProvider])
def test_adapters_raise_provider_error_without_leaking_body(cls):
    def handler(request):
        return httpx.Response(500, text="internal error containing document text")

    p = cls(api_key="k", model="m", client=_client(handler))
    with pytest.raises(ProviderError) as exc:
        p.extract("doc")
    assert "HTTP 500" in str(exc.value)
    assert "document text" not in str(exc.value)


@pytest.mark.parametrize("cls", [AnthropicProvider, GeminiProvider, OpenAIProvider])
def test_adapters_reject_unexpected_shape(cls):
    p = cls(api_key="k", model="m", client=_client(lambda r: httpx.Response(200, json={"weird": True})))
    with pytest.raises(ProviderError, match="unexpected response shape"):
        p.extract("doc")
