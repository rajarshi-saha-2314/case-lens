"""Per-account behavioural features for anomaly scoring (computed from transactions only, never labels)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.detection.rules.base import AccountContext

# Feature set chosen by ablation on tuning seeds (7, 123, 2024, 99), see docs/DECISIONS.md. Pure size/volume
# and "one big event" features were dropped: they flag legitimate traders and property buyers, and one-off
# size is already covered by the LARGE_VALUE rule.
FEATURES = [
    "active_day_ratio",  # share of days with any activity (mules/shells are dormant then bursty)
    "cash_in_ratio",  # share of inflow volume that is cash
    "near_threshold_ratio",  # share of credits that are cash just under the INR 50k threshold
    "fast_pass_through",  # share of large inflows (>=50k) that leave again within 48h
    "log_mid_payers",  # distinct counterparties paying in >= 5k (fan-in)
    "night_ratio",  # share of transactions between 00:00 and 06:00
    "round_ratio",  # share of >=50k transactions that are multiples of 10k
    "wire_share",  # share of volume via international wire
    "net_retention",  # (in - out) / in, clipped to [-1, 1]
    "round_trip_ratio",  # share of large outflows that come back (+-5%) from a different party within 10 days
]
# Computed and stored on alerts for analyst context, but not fed to the model.
CONTEXT_FEATURES = ["log_txn_count", "log_inflow", "burst_share", "log_max_to_median"]

THRESHOLD = 50_000.0


def account_features(ctx: AccountContext, days: int) -> dict[str, float]:
    t = ctx.txns
    if t.empty:
        return dict.fromkeys(FEATURES + CONTEXT_FEATURES, 0.0)
    amt = t["amount"].to_numpy(dtype=float)
    is_credit = (t["direction"] == "credit").to_numpy()
    inflow, outflow = amt[is_credit].sum(), amt[~is_credit].sum()
    volume = amt.sum()
    credits, debits = t[is_credit], t[~is_credit]

    near = credits[
        (credits["channel"] == "cash")
        & (credits["amount"] >= 0.9 * THRESHOLD)
        & (credits["amount"] < THRESHOLD)
    ]

    big_in = credits[credits["amount"] >= THRESHOLD]
    moved = 0.0
    if not big_in.empty and not debits.empty:
        d_ts = debits["ts"].to_numpy(dtype="datetime64[ns]")
        d_amt = debits["amount"].to_numpy(dtype=float)
        cum = np.concatenate([[0.0], np.cumsum(d_amt)])
        for ts, a in zip(big_in["ts"].to_numpy(dtype="datetime64[ns]"), big_in["amount"], strict=True):
            lo = np.searchsorted(d_ts, ts, side="right")
            hi = np.searchsorted(d_ts, ts + np.timedelta64(48, "h"), side="right")
            moved += min(cum[hi] - cum[lo], a)
    fast_pass = moved / big_in["amount"].sum() if not big_in.empty else 0.0

    round_trip = _round_trip_ratio(credits, debits)

    big = amt[amt >= THRESHOLD]
    daily = t.set_index("ts")["amount"].resample("1D").sum()
    burst = daily.rolling(7, min_periods=1).sum().max() / volume if volume else 0.0
    hours = t["ts"].dt.hour

    return {
        "log_txn_count": float(np.log1p(len(t))),
        "log_inflow": float(np.log1p(inflow)),
        "active_day_ratio": float(t["ts"].dt.normalize().nunique() / max(days, 1)),
        "cash_in_ratio": float(credits.loc[credits["channel"] == "cash", "amount"].sum() / inflow)
        if inflow
        else 0.0,
        "near_threshold_ratio": float(len(near) / len(credits)) if len(credits) else 0.0,
        "fast_pass_through": float(fast_pass),
        "log_mid_payers": float(
            np.log1p(credits.loc[credits["amount"] >= 5_000, "counterparty_name"].nunique())
        ),
        "night_ratio": float((hours < 6).mean()),
        "round_ratio": float((big % 10_000 == 0).mean()) if len(big) else 0.0,
        "log_max_to_median": float(np.log(amt.max() / max(np.median(amt), 1.0))),
        "burst_share": float(burst),
        "wire_share": float(amt[(t["channel"] == "wire").to_numpy()].sum() / volume) if volume else 0.0,
        "net_retention": float(np.clip((inflow - outflow) / inflow, -1, 1)) if inflow else -1.0,
        "round_trip_ratio": round_trip,
    }


def _round_trip_ratio(
    credits: pd.DataFrame,
    debits: pd.DataFrame,
    min_amount: float = 100_000,
    tolerance: float = 0.05,
    days: int = 10,
) -> float:
    """Funds that leave and return at a similar amount from a *different* counterparty (round-tripping)."""
    big_out = debits[debits["amount"] >= min_amount]
    if big_out.empty:
        return 0.0
    big_in = credits[credits["amount"] >= min_amount * (1 - tolerance)]
    returned = 0
    for _, d in big_out.iterrows():
        back = big_in[
            (big_in["ts"] > d["ts"])
            & (big_in["ts"] <= d["ts"] + pd.Timedelta(days=days))
            & ((big_in["amount"] - d["amount"]).abs() <= tolerance * d["amount"])
            & (big_in["counterparty_name"] != d["counterparty_name"])
        ]
        returned += not back.empty
    return returned / len(big_out)


def build_feature_frame(contexts: list[AccountContext], days: int = 60) -> pd.DataFrame:
    rows = {ctx.account_id: account_features(ctx, days) for ctx in contexts}
    return pd.DataFrame.from_dict(rows, orient="index")[FEATURES + CONTEXT_FEATURES].sort_index()
