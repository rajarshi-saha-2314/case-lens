"""Azure OpenAI: same interface, different client. In Azure the `model` is the deployment name."""

from __future__ import annotations

from typing import Any

from openai import AsyncAzureOpenAI

from app.llm.openai_compatible import OpenAICompatibleProvider


class AzureOpenAIProvider(OpenAICompatibleProvider):
    name = "azure_openai"

    def __init__(
        self, endpoint: str, api_key: str, deployment: str, api_version: str, client: Any | None = None
    ) -> None:
        client = client or AsyncAzureOpenAI(
            azure_endpoint=endpoint, api_key=api_key, api_version=api_version, max_retries=0, timeout=60
        )
        super().__init__(client, deployment)
