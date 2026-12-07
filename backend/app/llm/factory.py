"""Pick the LLM provider from LLM_PROVIDER (groq | azure | fake). Swapping providers is config-only."""

from __future__ import annotations

from app.core.config import Settings, get_settings
from app.llm.base import LLMProvider


class ProviderConfigError(RuntimeError):
    pass


def get_provider(settings: Settings | None = None) -> LLMProvider:
    s = settings or get_settings()
    match s.llm_provider.lower():
        case "groq":
            if not s.groq_api_key:
                raise ProviderConfigError("LLM_PROVIDER=groq but GROQ_API_KEY is not set")
            from app.llm.groq_provider import GroqProvider

            return GroqProvider(api_key=s.groq_api_key, model=s.groq_model, base_url=s.groq_base_url)
        case "azure" | "azure_openai":
            if not (s.azure_openai_endpoint and s.azure_openai_api_key and s.azure_openai_deployment):
                raise ProviderConfigError(
                    "LLM_PROVIDER=azure needs AZURE_OPENAI_ENDPOINT, _API_KEY and _DEPLOYMENT"
                )
            from app.llm.azure_openai_provider import AzureOpenAIProvider

            return AzureOpenAIProvider(
                endpoint=s.azure_openai_endpoint,
                api_key=s.azure_openai_api_key,
                deployment=s.azure_openai_deployment,
                api_version=s.azure_openai_api_version,
            )
        case "fake":
            from app.llm.fake_provider import FakeProvider

            return FakeProvider()
        case other:
            raise ProviderConfigError(f"Unknown LLM_PROVIDER '{other}' (expected groq | azure | fake)")
