import json

from app.agent.investigator import TRUNCATION_NOTE, estimate_tokens, fit_context_budget


def test_large_tool_results_are_truncated_to_fit_budget():
    messages = [
        {"role": "system", "content": "s" * 400},
        {"role": "user", "content": "brief"},
        {"role": "tool", "tool_call_id": "1", "content": json.dumps({"rows": ["x" * 50] * 300})},
        {"role": "tool", "tool_call_id": "2", "content": json.dumps({"rows": ["y" * 50] * 40})},
    ]
    assert estimate_tokens(messages) > 2000
    n = fit_context_budget(messages, 2000)
    assert n >= 1 and estimate_tokens(messages) <= 2000
    assert messages[2]["content"].endswith(TRUNCATION_NOTE)
    assert messages[0]["content"] == "s" * 400 and messages[1]["content"] == "brief"  # never touches prompts


def test_within_budget_is_untouched():
    messages = [{"role": "tool", "tool_call_id": "1", "content": "short"}]
    assert fit_context_budget(messages, 2000) == 0 and messages[0]["content"] == "short"
