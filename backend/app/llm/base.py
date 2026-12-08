"""Provider-agnostic LLM interface (Strategy pattern). The agent only ever talks to `LLMProvider`."""

from __future__ import annotations

import asyncio
import logging
import random
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

log = logging.getLogger("caselens.llm")
T = TypeVar("T")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    content: str | None
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""
    finish_reason: str | None = None


class LLMError(Exception):
    pass


class LLMRateLimitError(LLMError):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class LLMProvider(ABC):
    name: str = "base"
    model: str = ""

    @abstractmethod
    async def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        response_format: dict[str, Any] | None = None,
        temperature: float = 0.1,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        """messages/tools use the OpenAI chat-completions shape, the de-facto common format."""


async def with_rate_limit_retry[T](
    fn: Callable[[], Awaitable[T]],
    *,
    max_retries: int = 4,
    base_delay: float = 2.0,
    max_delay: float = 30.0,
    max_wait: float = 120.0,
    sleep: Callable[[float], Awaitable[None]] | None = None,
) -> T:
    """Exponential backoff with jitter on 429s; honours Retry-After when the provider sends one.

    If the provider asks us to wait longer than `max_wait` (e.g. a daily token quota is exhausted), fail fast
    instead of hanging: an interactive request should not block for minutes.
    """
    sleep = sleep or asyncio.sleep
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except LLMRateLimitError as exc:
            if attempt == max_retries or (exc.retry_after or 0) > max_wait:
                raise
            delay = exc.retry_after or min(max_delay, base_delay * 2**attempt) * (0.8 + 0.4 * random.random())
            log.warning(
                "LLM rate limited (attempt %d/%d), backing off %.1fs", attempt + 1, max_retries, delay
            )
            await sleep(delay)
    raise AssertionError("unreachable")
