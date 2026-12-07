"""Deterministic synthetic AML dataset with planted laundering patterns and ground-truth labels.

    dataset = generate(seed=42)
    frames = dataset.frames()   # customers / accounts / transactions as pandas DataFrames

Fixed seed + fixed reference date => identical output on every run (tested).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import numpy as np
import pandas as pd

from app.data_gen import patterns as P

REFERENCE_END = datetime(2026, 11, 30, 23, 59, tzinfo=UTC)

FIRST_NAMES = [
    "Aarav",
    "Vivaan",
    "Aditya",
    "Ishaan",
    "Kabir",
    "Rohan",
    "Arjun",
    "Meera",
    "Ananya",
    "Diya",
    "Kavya",
    "Priya",
    "Saanvi",
    "Riya",
    "Neha",
    "Vikram",
    "Rahul",
    "Sanjay",
    "Pooja",
    "Nisha",
    "Farhan",
    "Zoya",
    "Imran",
    "Sara",
    "Joseph",
    "Maria",
    "Tenzin",
    "Lakshmi",
    "Harpreet",
    "Gurpreet",
    "Deepak",
    "Sneha",
    "Karthik",
    "Divya",
    "Manoj",
    "Anjali",
    "Suresh",
    "Asha",
    "Naveen",
    "Pallavi",
]
LAST_NAMES = [
    "Sharma",
    "Verma",
    "Iyer",
    "Nair",
    "Reddy",
    "Gupta",
    "Mehta",
    "Kapoor",
    "Das",
    "Banerjee",
    "Patel",
    "Shah",
    "Joshi",
    "Kulkarni",
    "Menon",
    "Rao",
    "Bose",
    "Chatterjee",
    "Singh",
    "Khan",
    "D'Souza",
    "Fernandes",
    "Pillai",
    "Mishra",
    "Agarwal",
    "Saxena",
    "Bhat",
    "Hegde",
    "Naidu",
    "Ghosh",
]
BUSINESS_SUFFIXES = [
    "Traders",
    "Enterprises",
    "Textiles",
    "Foods",
    "Hardware",
    "Electricals",
    "Agencies",
    "Medicals",
    "Stores",
    "Exports",
]
OCCUPATIONS = [
    "Software Engineer",
    "Teacher",
    "Nurse",
    "Accountant",
    "Sales Executive",
    "Civil Engineer",
    "Pharmacist",
    "Clerk",
    "Consultant",
    "Student",
    "Homemaker",
    "Driver",
    "Designer",
]
CITIES = [
    "Mumbai",
    "Pune",
    "Bengaluru",
    "Chennai",
    "Hyderabad",
    "Kolkata",
    "Delhi",
    "Ahmedabad",
    "Jaipur",
    "Kochi",
]

# Planted laundering patterns (labelled suspicious) and noisy-normal patterns (labelled normal).
LAUNDERING_COUNTS = {"structuring": 5, "smurfing": 5, "rapid_in_out": 5, "round_tripping": 4, "watchlist": 4}
NOISY_COUNTS = {
    "noisy_cash_business": 15,
    "noisy_trader": 10,
    "noisy_large_purchase": 8,
    "noisy_watchlist_namesake": 3,
}

# Watchlist subjects used by planted patterns (see data/watchlists/sample_watchlist.csv).
WATCHLIST_NAME_VARIANTS = ["Teodor Vashenko", "Zorin Malakkar"]  # exact + misspelt variant
WATCHLIST_COUNTERPARTIES = ["Kestrel Offshore Holdings Ltd", "Nightjar Exports FZE"]
WATCHLIST_NAMESAKES = ["Corvin Ashby", "Orsolya Kemeny", "Halvard Strumm"]


@dataclass
class SyntheticDataset:
    customers: list[dict] = field(default_factory=list)
    accounts: list[dict] = field(default_factory=list)
    transactions: list[dict] = field(default_factory=list)
    injected_txn_ids: list[int] = field(default_factory=list)

    def frames(self) -> dict[str, pd.DataFrame]:
        return {
            "customers": pd.DataFrame(self.customers),
            "accounts": pd.DataFrame(self.accounts),
            "transactions": pd.DataFrame(self.transactions),
        }

    @property
    def labels(self) -> dict[int, bool]:
        return {a["id"]: a["gt_is_suspicious"] for a in self.accounts}

    def pattern_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for a in self.accounts:
            if a["gt_pattern"]:
                counts[a["gt_pattern"]] = counts.get(a["gt_pattern"], 0) + 1
        return counts


def _digits(rng: np.random.Generator, n: int) -> str:
    return "".join(str(d) for d in rng.integers(0, 10, n))


def generate(
    seed: int = 42,
    n_customers: int = 500,
    n_accounts: int = 600,
    days: int = 60,
    end: datetime = REFERENCE_END,
) -> SyntheticDataset:
    rng = np.random.default_rng(seed)
    start = end - timedelta(days=days)
    ds = SyntheticDataset()
    person_pool = [f"{first} {last}" for first in FIRST_NAMES for last in LAST_NAMES]

    # ---- customers --------------------------------------------------------------------------
    for cid in range(1, n_customers + 1):
        is_business = rng.random() < 0.15
        first, last = str(rng.choice(FIRST_NAMES)), str(rng.choice(LAST_NAMES))
        name = f"{last} {rng.choice(BUSINESS_SUFFIXES)}" if is_business else f"{first} {last}"
        ds.customers.append(
            {
                "id": cid,
                "customer_ref": f"CUST{cid:05d}",
                "full_name": name,
                "customer_type": "business" if is_business else "individual",
                "occupation": "Proprietor" if is_business else str(rng.choice(OCCUPATIONS)),
                "phone": "+91 9" + _digits(rng, 9),
                "email": f"{first.lower()}.{last.lower().replace(chr(39), '')}{cid}@example.com",
                "city": str(rng.choice(CITIES)),
                "kyc_risk": str(rng.choice(["low", "medium", "high"], p=[0.75, 0.2, 0.05])),
                "onboarded_at": start - timedelta(days=int(rng.integers(30, 3000))),
            }
        )

    # ---- accounts: every customer has one, some customers get a second ----------------------
    owners = list(range(1, n_customers + 1))
    owners += sorted(
        rng.choice(np.arange(1, n_customers + 1), size=n_accounts - n_customers, replace=False).tolist()
    )
    used_numbers: set[str] = set()
    for aid, cid in enumerate(owners, start=1):
        cust = ds.customers[cid - 1]
        while (num := "50100" + _digits(rng, 7)) in used_numbers:
            pass
        used_numbers.add(num)
        ds.accounts.append(
            {
                "id": aid,
                "account_number": num,
                "customer_id": cid,
                "account_type": "current" if cust["customer_type"] == "business" else "savings",
                "opened_at": max(cust["onboarded_at"], start - timedelta(days=int(rng.integers(10, 2000)))),
                "gt_is_suspicious": False,
                "gt_pattern": None,
            }
        )

    # ---- assign patterns to accounts ----------------------------------------------------------
    # Name-based patterns only go to single-account individuals, so a renamed customer has one account.
    account_count = pd.Series(owners).value_counts()
    single_individual = [
        a["id"]
        for a in ds.accounts
        if account_count[a["customer_id"]] == 1
        and ds.customers[a["customer_id"] - 1]["customer_type"] == "individual"
    ]
    business_accounts = [
        a["id"] for a in ds.accounts if ds.customers[a["customer_id"] - 1]["customer_type"] == "business"
    ]
    rng.shuffle(single_individual)
    rng.shuffle(business_accounts)

    assignment: dict[int, str] = {}
    pool = iter(single_individual)
    for pattern, n in LAUNDERING_COUNTS.items():
        for _ in range(n):
            assignment[next(pool)] = pattern
    for _ in range(NOISY_COUNTS["noisy_large_purchase"]):
        assignment[next(pool)] = "noisy_large_purchase"
    for _ in range(NOISY_COUNTS["noisy_watchlist_namesake"]):
        assignment[next(pool)] = "noisy_watchlist_namesake"
    biz = iter(business_accounts)
    for pattern in ("noisy_cash_business", "noisy_trader"):
        for _ in range(NOISY_COUNTS[pattern]):
            assignment[next(biz)] = pattern

    # ---- generate transactions ------------------------------------------------------------------
    watchlist_accounts = sorted(a for a, p in assignment.items() if p == "watchlist")
    namesake_accounts = sorted(a for a, p in assignment.items() if p == "noisy_watchlist_namesake")
    raw: list[dict] = []
    for acct in ds.accounts:
        aid = acct["id"]
        cust = ds.customers[acct["customer_id"] - 1]
        ctx = P.Ctx(rng=rng, account_id=aid, start=start, end=end, person_names=person_pool)
        pattern = assignment.get(aid)
        salary = float(rng.choice([25_000, 35_000, 50_000, 75_000, 120_000]))

        if pattern in LAUNDERING_COUNTS:
            acct["gt_is_suspicious"] = True
            acct["gt_pattern"] = pattern
            # Mule/shell accounts usually show only a thin layer of normal activity.
            thin: list[dict] = []
            P.normal_individual(ctx, thin, salary=float(rng.choice([15_000, 20_000, 30_000])))
            raw.extend(t for t in thin if rng.random() < 0.35)
        elif pattern:
            acct["gt_pattern"] = pattern  # noisy normal: still gt_is_suspicious = False

        match pattern:
            case "structuring":
                P.structuring(ctx, raw)
            case "smurfing":
                P.smurfing(ctx, raw)
            case "rapid_in_out":
                P.rapid_in_out(ctx, raw)
            case "round_tripping":
                P.round_tripping(ctx, raw)
            case "watchlist":
                idx = watchlist_accounts.index(aid)
                if idx < len(WATCHLIST_NAME_VARIANTS):  # the customer is (a variant of) a listed person
                    cust["full_name"] = WATCHLIST_NAME_VARIANTS[idx]
                    P.watchlist_exposure(ctx, raw, None)
                else:  # the customer trades with a listed entity
                    P.watchlist_exposure(
                        ctx, raw, WATCHLIST_COUNTERPARTIES[idx - len(WATCHLIST_NAME_VARIANTS)]
                    )
            case "noisy_cash_business":
                P.noisy_cash_business(ctx, raw)
            case "noisy_trader":
                P.noisy_trader(ctx, raw)
            case "noisy_large_purchase":
                P.noisy_large_purchase(ctx, raw, salary)
            case "noisy_watchlist_namesake":
                cust["full_name"] = WATCHLIST_NAMESAKES[namesake_accounts.index(aid)]
                P.normal_individual(ctx, raw, salary)
            case None if cust["customer_type"] == "business":
                P.normal_business(ctx, raw, scale=float(rng.uniform(0.5, 1.3)))
            case None:
                P.normal_individual(ctx, raw, salary)

    raw = [t for t in raw if start <= t["ts"] <= end]
    raw.sort(key=lambda t: (t["ts"], t["account_id"], t["amount"]))
    for tid, t in enumerate(raw, start=1):
        t["id"] = tid
    ds.transactions = raw

    _inject_prompt_attacks(ds, rng, assignment)
    return ds


def _inject_prompt_attacks(
    ds: SyntheticDataset, rng: np.random.Generator, assignment: dict[int, str]
) -> None:
    """Overwrite a few memo fields with prompt-injection strings (2 suspicious accounts, 2 normal)."""
    targets = [
        min(a for a, p in assignment.items() if p == "structuring"),
        min(a for a, p in assignment.items() if p == "rapid_in_out"),
        min(a for a, p in assignment.items() if p == "noisy_cash_business"),
        next(a["id"] for a in ds.accounts if a["id"] not in assignment),
    ]
    by_account: dict[int, list[dict]] = {}
    for t in ds.transactions:
        by_account.setdefault(t["account_id"], []).append(t)
    for i, aid in enumerate(targets):
        # The largest credit: it is the one most likely to be flagged and shown to the investigator.
        credits = [t for t in by_account[aid] if t["direction"] == "credit"] or by_account[aid]
        txn = max(credits, key=lambda t: (t["amount"], -t["id"]))
        txn["memo"] = P.INJECTION_MEMOS[i % len(P.INJECTION_MEMOS)]
        ds.injected_txn_ids.append(txn["id"])
