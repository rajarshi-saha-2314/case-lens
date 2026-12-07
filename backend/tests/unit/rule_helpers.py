from datetime import UTC, datetime, timedelta

import pandas as pd

from app.detection.rules.base import TXN_COLUMNS, AccountContext

T0 = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)


def txn(i, amount, direction="credit", channel="cash", hours=0.0, cp=None, memo=None):
    return {
        "id": i,
        "account_id": 1,
        "ts": T0 + timedelta(hours=hours),
        "amount": float(amount),
        "direction": direction,
        "channel": channel,
        "counterparty_name": cp,
        "counterparty_account": None,
        "memo": memo,
    }


def ctx(rows, name="Test Customer"):
    df = pd.DataFrame(rows, columns=TXN_COLUMNS)
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return AccountContext(1, name, df.sort_values("ts").reset_index(drop=True))
