"""LLM provider factories.

Returns a ChatModel instance based on LLM_PROVIDER setting.
Supports groq, mistral, openrouter, and fake (for tests/local dev).

Task 8: Provider fallback - if primary returns 429 or 5xx, fail over to fallback.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

from app.config import settings


def _create_groq_model() -> "BaseChatModel":
    from langchain_groq import ChatGroq
    return ChatGroq(
        model=settings.llm_primary_model or "llama-3.1-8b-instant",
        api_key=settings.groq_api_key,
    )


def _create_mistral_model() -> "BaseChatModel":
    from langchain_mistralai import ChatMistralAI
    return ChatMistralAI(
        model=settings.llm_fallback_model or "mistral-small-latest",
        api_key=settings.mistral_api_key,  # type: ignore[arg-type]
    )


def _create_openrouter_model() -> "BaseChatModel":
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=settings.llm_fallback_model or "openrouter/auto",
        api_key=settings.openrouter_api_key,
        base_url="https://openrouter.ai/api/v1",
    )


_PROVIDER_FACTORIES = {
    "groq": _create_groq_model,
    "mistral": _create_mistral_model,
    "openrouter": _create_openrouter_model,
}


def get_chat_model() -> "BaseChatModel":
    """Instantiate the primary chat model based on LLM_PROVIDER.

    For real providers (not "fake"), wraps with fallback logic:
    if primary returns 429 or 5xx, fails over to next provider.
    """
    provider = settings.llm_provider

    if provider == "fake":
        from langchain_core.language_models.fake_chat_models import FakeListChatModel
        return FakeListChatModel(responses=["Hello! I am a fake LLM for testing."])

    if provider not in _PROVIDER_FACTORIES:
        raise ValueError(f"Unknown LLM_PROVIDER: {provider!r}")

    # Create primary model
    primary_factory = _PROVIDER_FACTORIES[provider]
    primary_model = primary_factory()

    # For non-fake providers, wrap with fallback chain
    fallback_providers = [p for p in _PROVIDER_FACTORIES.keys() if p != provider]
    return _FallbackChatModel(primary_model, fallback_providers)


class _FallbackChatModel:
    """Wrapper that attempts primary model, then falls back on 429/5xx errors."""

    def __init__(self, primary: "BaseChatModel", fallback_keys: list[str]):
        self._primary = primary
        self._fallback_keys = fallback_keys
        self._fallback_models: list["BaseChatModel"] = []

    def _get_fallback_model(self, key: str) -> "BaseChatModel":
        """Lazily create fallback model."""
        for model in self._fallback_models:
            if type(model).__name__ == key.capitalize() + "Model":
                return model
        factory = _PROVIDER_FACTORIES[key]
        model = factory()
        self._fallback_models.append(model)
        return model

    def __getattr__(self, name: str):
        """Delegate all attribute access to primary model."""
        return getattr(self._primary, name)

    async def ainvoke(self, messages, config=None, **kwargs):
        """Try primary, then fallbacks on rate limit or server errors."""
        last_error = None

        # Try primary
        try:
            return await self._primary.ainvoke(messages, config, **kwargs)
        except Exception as e:
            last_error = e
            if not self._should_fallback(e):
                raise

        # Try fallbacks
        for fb_key in self._fallback_keys:
            try:
                fb_model = self._get_fallback_model(fb_key)
                return await fb_model.ainvoke(messages, config, **kwargs)
            except Exception as e:
                last_error = e
                if not self._should_fallback(e):
                    raise
                continue

        # All failed
        raise last_error

    async def astream(self, messages, config=None, **kwargs):
        """Stream from primary, then fallbacks on rate limit or server errors."""
        last_error = None

        # Try primary
        try:
            async for chunk in self._primary.astream(messages, config, **kwargs):
                yield chunk
            return
        except Exception as e:
            last_error = e
            if not self._should_fallback(e):
                raise

        # Try fallbacks
        for fb_key in self._fallback_keys:
            try:
                fb_model = self._get_fallback_model(fb_key)
                async for chunk in fb_model.astream(messages, config, **kwargs):
                    yield chunk
                return
            except Exception as e:
                last_error = e
                if not self._should_fallback(e):
                    raise
                continue

        # All failed
        raise last_error

    def _should_fallback(self, error: Exception) -> bool:
        """Check if error indicates we should try fallback (429 or 5xx)."""
        error_str = str(error).lower()
        # Check for rate limit (429) or server errors (5xx)
        if "429" in error_str:
            return True
        if "rate limit" in error_str:
            return True
        # Check for 5xx errors
        for code in ["500", "502", "503", "504"]:
            if code in error_str:
                return True
        return False


def get_embedding_model():
    """Instantiate the embedding model (Mistral mistral-embed)."""
    from langchain_mistralai import MistralAIEmbeddings
    return MistralAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.mistral_api_key,  # type: ignore[arg-type]
    )