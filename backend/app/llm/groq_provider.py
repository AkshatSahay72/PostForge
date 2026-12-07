import time

import httpx

from app.core.config import Settings, get_settings
from app.llm.base import LLMProviderError, LLMRateLimitError, LLMResult

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqLLMProvider:
    """Groq API JSON-mode implementation of LLMProvider."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int | None = None,
    ) -> LLMResult:
        if not self.settings.groq_api_key:
            raise LLMProviderError("GROQ_API_KEY is not configured")

        cap = max_tokens or self.settings.groq_max_tokens
        payload = {
            "model": self.settings.groq_model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": cap,
            "response_format": {"type": "json_object"},
        }
        headers = {
            "Authorization": f"Bearer {self.settings.groq_api_key}",
            "Content-Type": "application/json",
        }

        backoffs = (0.8, 1.6)
        last_exc: Exception | None = None
        for attempt in range(len(backoffs) + 1):
            try:
                with httpx.Client(timeout=30.0) as client:
                    resp = client.post(GROQ_CHAT_COMPLETIONS_URL, json=payload, headers=headers)
                if resp.status_code == 429:
                    if attempt < len(backoffs):
                        time.sleep(backoffs[attempt])
                        continue
                    raise LLMRateLimitError(
                        "AI layout service is temporarily busy (rate limit). Please try again shortly."
                    )
                resp.raise_for_status()
                data = resp.json()
                choice = data["choices"][0]["message"]["content"]
                usage = data.get("usage") or {}
                return LLMResult(
                    content=choice,
                    prompt_tokens=int(usage.get("prompt_tokens", 0)),
                    completion_tokens=int(usage.get("completion_tokens", 0)),
                    total_tokens=int(usage.get("total_tokens", 0)),
                    model=str(data.get("model", self.settings.groq_model)),
                )
            except LLMRateLimitError:
                raise
            except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
                last_exc = exc
                break

        raise LLMProviderError(f"Groq API call failed: {last_exc}") from last_exc
