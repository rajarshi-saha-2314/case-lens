import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import openai
import pytest

from app.core.config import Settings
from app.llm import base
from app.llm.azure_openai_provider import AzureOpenAIProvider
from app.llm.factory import ProviderConfigError, get_provider
from app.llm.fake_provider import FakeProvider
from app.llm.groq_provider import GroqProvider


def completion(content=None, tool_calls=None, model="m"):
    msg = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(
        choices=[SimpleNamespace(message=msg, finish_reason="stop")],
        model=model,
        usage=SimpleNamespace(prompt_tokens=11, completion_tokens=7),
    )


def mock_client(*side_effect):
    create = AsyncMock(side_effect=list(side_effect))
    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), create


def rate_limit_error():
    resp = httpx.Response(
        429, request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    )
    return openai.RateLimitError("rate limited", response=resp, body=None)


async def test_groq_provider_converts_tool_calls_and_usage():
    tc = SimpleNamespace(id="c1", function=SimpleNamespace(name="get_account_profile", arguments='{"x": 1}'))
    client, create = mock_client(completion(tool_calls=[tc], model="openai/gpt-oss-120b"))
    p = GroqProvider(api_key="k", model="openai/gpt-oss-120b", client=client)
    tools = [{"type": "function", "function": {"name": "get_account_profile", "parameters": {}}}]
    r = await p.chat([{"role": "user", "content": "hi"}], tools=tools)
    assert r.tool_calls[0].name == "get_account_profile" and r.tool_calls[0].arguments == {"x": 1}
    assert (r.prompt_tokens, r.completion_tokens, r.model) == (11, 7, "openai/gpt-oss-120b")
    kwargs = create.call_args.kwargs
    assert (
        kwargs["model"] == "openai/gpt-oss-120b"
        and kwargs["tools"] == tools
        and kwargs["tool_choice"] == "auto"
    )


async def test_rate_limit_is_retried_with_backoff(monkeypatch):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)

    monkeypatch.setattr(base.asyncio, "sleep", fake_sleep)
    client, create = mock_client(rate_limit_error(), rate_limit_error(), completion(content='{"ok": true}'))
    r = await GroqProvider(api_key="k", model="m", client=client).chat(
        [{"role": "user", "content": "x"}], response_format={"type": "json_object"}
    )
    assert json.loads(r.content) == {"ok": True}
    assert create.await_count == 3 and len(sleeps) == 2 and sleeps[1] > sleeps[0] * 1.2  # exponential


async def test_rate_limit_gives_up_after_max_retries(monkeypatch):
    monkeypatch.setattr(base.asyncio, "sleep", AsyncMock())
    client, _ = mock_client(*[rate_limit_error() for _ in range(10)])
    p = GroqProvider(api_key="k", model="m", client=client)
    p.max_retries = 2
    with pytest.raises(base.LLMRateLimitError):
        await p.chat([{"role": "user", "content": "x"}])


async def test_azure_provider_same_interface_uses_deployment_as_model():
    client, create = mock_client(completion(content="hello", model="gpt-4o-mini-2024"))
    p = AzureOpenAIProvider(
        endpoint="https://x.openai.azure.com",
        api_key="k",
        deployment="caselens-gpt4o",
        api_version="2024-10-21",
        client=client,
    )
    r = await p.chat([{"role": "user", "content": "x"}])
    assert p.name == "azure_openai" and r.content == "hello"
    assert create.call_args.kwargs["model"] == "caselens-gpt4o"


def test_factory_selects_provider_from_config():
    assert isinstance(get_provider(Settings(llm_provider="fake")), FakeProvider)
    assert isinstance(get_provider(Settings(llm_provider="groq", groq_api_key="k")), GroqProvider)
    azure = Settings(
        llm_provider="azure",
        azure_openai_endpoint="https://x.openai.azure.com",
        azure_openai_api_key="k",
        azure_openai_deployment="d",
    )
    assert isinstance(get_provider(azure), AzureOpenAIProvider)


@pytest.mark.parametrize(
    "settings",
    [
        Settings(llm_provider="groq", groq_api_key=""),
        Settings(llm_provider="azure"),
        Settings(llm_provider="nope"),
    ],
)
def test_factory_rejects_incomplete_config(settings):
    with pytest.raises(ProviderConfigError):
        get_provider(settings)


async def test_long_retry_after_fails_fast_instead_of_hanging(monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr(base.asyncio, "sleep", sleep)

    async def quota_exhausted():
        raise base.LLMRateLimitError("daily tokens exhausted", retry_after=983.0)

    with pytest.raises(base.LLMRateLimitError):
        await base.with_rate_limit_retry(quota_exhausted, max_wait=120)
    sleep.assert_not_awaited()
