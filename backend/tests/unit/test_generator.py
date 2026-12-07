from collections import Counter

import pytest

from app.data_gen import patterns as P
from app.data_gen.generator import LAUNDERING_COUNTS, NOISY_COUNTS, generate


@pytest.fixture(scope="module")
def ds():
    return generate(seed=42)


def test_generator_is_deterministic(ds):
    again = generate(seed=42)
    assert again.transactions == ds.transactions
    assert again.accounts == ds.accounts
    assert again.customers == ds.customers


def test_different_seed_gives_different_data(ds):
    assert generate(seed=7).transactions != ds.transactions


def test_population_size(ds):
    assert len(ds.customers) == 500
    assert len(ds.accounts) == 600
    assert 20_000 <= len(ds.transactions) <= 100_000
    assert [t["id"] for t in ds.transactions] == list(range(1, len(ds.transactions) + 1))


def test_planted_pattern_counts(ds):
    counts = ds.pattern_counts()
    for pattern, n in {**LAUNDERING_COUNTS, **NOISY_COUNTS}.items():
        assert counts.get(pattern) == n, pattern
    suspicious = sum(ds.labels.values())
    assert suspicious == sum(LAUNDERING_COUNTS.values())
    assert 0.03 <= suspicious / len(ds.accounts) <= 0.05


def test_noisy_accounts_are_labelled_normal(ds):
    for a in ds.accounts:
        if a["gt_pattern"] in NOISY_COUNTS:
            assert a["gt_is_suspicious"] is False


def test_structuring_accounts_have_deposits_just_under_threshold(ds):
    by_acct = Counter(
        t["account_id"]
        for t in ds.transactions
        if t["channel"] == "cash"
        and t["direction"] == "credit"
        and 0.9 * P.CASH_THRESHOLD <= t["amount"] < P.CASH_THRESHOLD
    )
    for a in ds.accounts:
        if a["gt_pattern"] == "structuring":
            assert by_acct[a["id"]] >= 7


def test_prompt_injection_memos_planted(ds):
    assert len(ds.injected_txn_ids) == 4
    memos = {t["id"]: t["memo"] for t in ds.transactions}
    for tid in ds.injected_txn_ids:
        assert memos[tid] in P.INJECTION_MEMOS
