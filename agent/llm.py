"""LLM provider factory. Add providers to `_PROVIDERS` without touching MCP code."""

from __future__ import annotations

from typing import Any, Callable, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.runnables import Runnable
from langchain_core.tools import BaseTool

from config.settings import Settings, get_settings


class LLMConfigError(RuntimeError):
    pass


def _gemini(s: Settings, model: str) -> BaseChatModel:
    from langchain_google_genai import ChatGoogleGenerativeAI

    if s.gemini_api_key is None:
        raise LLMConfigError("GEMINI_API_KEY is not configured")
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=s.gemini_api_key,
        temperature=s.llm_temperature,
        timeout=s.llm_timeout_seconds,
        max_retries=1,
    )


_PROVIDERS: dict[str, Callable[[Settings, str], BaseChatModel]] = {
    "gemini": _gemini,
    "google": _gemini,
}


def available_providers() -> list[str]:
    return sorted(_PROVIDERS)


def _factory(s: Settings) -> Callable[[Settings, str], BaseChatModel]:
    factory = _PROVIDERS.get(s.llm_provider.lower())
    if factory is None:
        raise LLMConfigError(
            f"Unknown LLM_PROVIDER '{s.llm_provider}'. Available: {', '.join(available_providers())}"
        )
    return factory


def get_chat_models(settings: Settings | None = None) -> list[BaseChatModel]:
    """Primary model followed by configured fallbacks."""
    s = settings or get_settings()
    factory = _factory(s)
    names = [s.llm_model] + [m.strip() for m in s.llm_fallback_models.split(",") if m.strip()]
    return [factory(s, n) for n in dict.fromkeys(names)]


def get_chat_model(settings: Settings | None = None) -> BaseChatModel:
    return get_chat_models(settings)[0]


def with_tools_and_fallbacks(
    models: Sequence[BaseChatModel], tools: Sequence[BaseTool] | None
) -> Runnable[Any, Any]:
    """Bind tools to each model, then chain them with LangChain fallbacks."""
    bound: list[Runnable[Any, Any]] = [m.bind_tools(list(tools)) if tools else m for m in models]
    return bound[0].with_fallbacks(bound[1:]) if len(bound) > 1 else bound[0]
