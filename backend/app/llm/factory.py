from __future__ import annotations

from fastapi import HTTPException, status

from app.core.config import settings
from app.llm.base import LLMProvider


def get_provider(provider: str | None = None, model: str | None = None) -> LLMProvider:
    """Return an LLM provider based on settings (or explicit overrides).

    "mock" needs no key and runs offline; "anthropic"/"openai" require an API key.
    """
    name = (provider or settings.LLM_PROVIDER).lower()
    model = model or settings.LLM_MODEL

    if name == "mock":
        from app.llm.mock import MockProvider

        return MockProvider(model=model)

    if name == "anthropic":
        if not settings.ANTHROPIC_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No Anthropic API key configured. Add one in settings or use the mock provider.",
            )
        from app.llm.anthropic import AnthropicProvider

        return AnthropicProvider(api_key=settings.ANTHROPIC_API_KEY, model=model)

    if name == "openai":
        if not settings.OPENAI_API_KEY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No OpenAI API key configured. Add one in settings or use the mock provider.",
            )
        from app.llm.openai import OpenAIProvider

        return OpenAIProvider(api_key=settings.OPENAI_API_KEY, model=model)

    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Unknown LLM provider '{name}'")
