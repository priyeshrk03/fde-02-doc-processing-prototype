"""Pluggable extraction providers. Choose one with the LLM_PROVIDER environment variable."""

from __future__ import annotations

import os
from collections.abc import Mapping

from app.providers.base import ExtractionProvider, ProviderConfigError, ProviderError
from app.providers.mock import MockExtractor

__all__ = ["ExtractionProvider", "ProviderConfigError", "ProviderError", "get_provider"]

DEFAULT_MODELS = {
    "anthropic": "claude-3-5-haiku-latest",
    "gemini": "gemini-2.0-flash",
    "openai": "gpt-4o-mini",
}


def get_provider(env: Mapping[str, str] | None = None) -> ExtractionProvider:
    env = os.environ if env is None else env
    name = (env.get("LLM_PROVIDER") or "mock").strip().lower()
    if name in {"mock", "local"}:
        return MockExtractor()
    if name == "anthropic":
        from app.providers.anthropic_provider import AnthropicProvider

        key = env.get("ANTHROPIC_API_KEY")
        cls, model = AnthropicProvider, env.get("ANTHROPIC_MODEL") or DEFAULT_MODELS["anthropic"]
    elif name == "gemini":
        from app.providers.gemini_provider import GeminiProvider

        key = env.get("GEMINI_API_KEY") or env.get("GOOGLE_API_KEY")
        cls, model = GeminiProvider, env.get("GEMINI_MODEL") or DEFAULT_MODELS["gemini"]
    elif name == "openai":
        from app.providers.openai_provider import OpenAIProvider

        key = env.get("OPENAI_API_KEY")
        cls, model = OpenAIProvider, env.get("OPENAI_MODEL") or DEFAULT_MODELS["openai"]
    else:
        raise ProviderConfigError(
            f"Unknown LLM_PROVIDER '{name}'. Use one of: mock, anthropic, gemini, openai"
        )
    if not key:
        raise ProviderConfigError(f"LLM_PROVIDER={name} needs an API key in the environment")
    return cls(api_key=key, model=model)
