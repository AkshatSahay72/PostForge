from dataclasses import dataclass
from typing import Protocol


class LLMRateLimitError(Exception):
    """Raised when the upstream LLM provider returns HTTP 429."""


class LLMProviderError(Exception):
    """Raised on non-retryable upstream LLM failures."""


@dataclass(frozen=True)
class LLMResult:
    content: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    model: str


class LLMProvider(Protocol):
    """Replaceable interface for JSON-mode LLM providers."""

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int = 600,
    ) -> LLMResult: ...
