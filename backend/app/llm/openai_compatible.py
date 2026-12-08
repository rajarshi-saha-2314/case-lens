"""Shared implementation for OpenAI-compatible chat-completions APIs (Groq, Azure OpenAI)."""

from __future__ import annotations

import json
from typing import Any

import openai

from app.llm.base import (
    LLMError,
    LLMProvider,
    LLMRateLimitError,
    LLMResponse,
    ToolCall,
    with_rate_limit_retry,
)


class OpenAICompatibleProvider(LLMProvider):
    def __init__(self, client: Any, model: str, *, max_retries: int = 6, max_wait: float = 120.0) -> None:
        self.client = client
        self.model = model
        self.max_retries = max_retries
        self.max_wait = max_wait  # batch jobs may raise this; interactive calls keep it short

    async def chat(
        self, messages, tools=None, response_format=None, temperature=0.1, max_tokens=None
    ) -> LLMResponse:
        kwargs: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        if response_format:
            kwargs["response_format"] = response_format
        if max_tokens:
            kwargs["max_tokens"] = max_tokens

        async def call():
            try:
                return await self.client.chat.completions.create(**kwargs)
            except openai.RateLimitError as exc:
                retry_after = None
                headers = getattr(getattr(exc, "response", None), "headers", None) or {}
                if headers.get("retry-after"):
                    try:
                        retry_after = float(headers["retry-after"])
                    except ValueError:
                        retry_after = None
                raise LLMRateLimitError(str(exc), retry_after) from exc
            except openai.APIError as exc:
                raise LLMError(f"{self.name} API error: {exc}") from exc

        resp = await with_rate_limit_retry(call, max_retries=self.max_retries, max_wait=self.max_wait)
        choice = resp.choices[0]
        calls = []
        for tc in choice.message.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_unparseable_arguments": tc.function.arguments}
            calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))
        usage = getattr(resp, "usage", None)
        return LLMResponse(
            content=choice.message.content,
            tool_calls=calls,
            prompt_tokens=getattr(usage, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(usage, "completion_tokens", 0) or 0,
            model=getattr(resp, "model", self.model) or self.model,
            finish_reason=choice.finish_reason,
        )
