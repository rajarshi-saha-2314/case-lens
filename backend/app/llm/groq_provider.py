"""Groq via its OpenAI-compatible endpoint, using the official `openai` SDK with a custom base URL."""

from __future__ import annotations

from typing import Any

from openai import AsyncOpenAI

from app.llm.openai_compatible import OpenAICompatibleProvider


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = "https://api.groq.com/openai/v1",
        client: Any | None = None,
    ) -> None:
        # SDK retries disabled: backoff on 429 is handled (and logged) by with_rate_limit_retry.
        client = client or AsyncOpenAI(api_key=api_key, base_url=base_url, max_retries=0, timeout=60)
        super().__init__(client, model)
