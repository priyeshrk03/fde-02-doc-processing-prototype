from __future__ import annotations

from app.providers.base import LLMProvider, ProviderError


class OpenAIProvider(LLMProvider):
    name = "openai"
    url = "https://api.openai.com/v1/chat/completions"

    def _complete(self, system: str, prompt: str) -> str:
        data = self._post(
            self.url,
            headers={"authorization": f"Bearer {self.api_key}", "content-type": "application/json"},
            payload={
                "model": self.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt},
                ],
            },
        )
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("openai: unexpected response shape") from exc
