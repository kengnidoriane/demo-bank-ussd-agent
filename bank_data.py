"""Synthetic data for "Demo Bank", a fictional bank in Liberia.

Everything here is invented: names, phone numbers, accounts, references.
Nothing comes from a real bank.
"""

import random
from datetime import datetime, timedelta

# Fixed seed: the same data on every run, so V1 and V2 can be compared fairly.
_rng = random.Random(42)

CUSTOMERS = {
    "0770000001": {"name": "Ama K.", "language": "en"},
    "0880000002": {"name": "Moses T.", "language": "en"},
    "0770000003": {"name": "Aïcha D.", "language": "fr"},
}

ACCOUNTS = {
    "0770000001": [
        {"account_id": "DB-LRD-1001", "currency": "LRD", "balance": 48_250.00},
        {"account_id": "DB-USD-1002", "currency": "USD", "balance": 312.40},
    ],
    "0880000002": [
        {"account_id": "DB-LRD-2001", "currency": "LRD", "balance": 3_120.75},
    ],
    "0770000003": [
        {"account_id": "DB-USD-3001", "currency": "USD", "balance": 1_045.10},
    ],
}

# Fee schedule (fictional). Flat fees depend on the account currency.
FEES = {
    "MOMO_TRANSFER": {"flat": {"LRD": 25.0, "USD": 0.15}, "percent": 0.5, "label": "Bank to mobile money transfer"},
    "ATM_WITHDRAWAL": {"flat": {"LRD": 50.0, "USD": 0.25}, "percent": 0.0, "label": "ATM withdrawal (other bank)"},
    "SMS_ALERT": {"flat": {"LRD": 15.0, "USD": 0.10}, "percent": 0.0, "label": "Monthly SMS alert fee"},
    "BILL_PAYMENT": {"flat": {"LRD": 10.0, "USD": 0.05}, "percent": 0.0, "label": "Bill payment (electricity, water)"},
    "DEPOSIT": {"flat": {"LRD": 0.0, "USD": 0.0}, "percent": 0.0, "label": "Cash deposit"},
}

_TX_TYPES = ["MOMO_TRANSFER", "ATM_WITHDRAWAL", "SMS_ALERT", "BILL_PAYMENT", "DEPOSIT"]


def _make_transactions(account: dict, count: int = 30) -> list[dict]:
    """Generate `count` fake transactions, newest first."""
    txs = []
    now = datetime(2026, 12, 18, 9, 0)
    for i in range(count):
        tx_type = _rng.choice(_TX_TYPES)
        amount = round(_rng.uniform(5, 400) if account["currency"] == "USD" else _rng.uniform(500, 20_000), 2)
        fee_rule = FEES[tx_type]
        fee = round(fee_rule["flat"][account["currency"]] + amount * fee_rule["percent"] / 100, 2)
        if tx_type == "SMS_ALERT":  # the charge itself is the monthly SMS fee
            amount, fee = fee_rule["flat"][account["currency"]], 0.0
        txs.append(
            {
                "transaction_id": f"TX{account['account_id'][-4:]}{i:03d}",
                "account_id": account["account_id"],
                "date": (now - timedelta(days=i, hours=_rng.randint(0, 10))).strftime("%Y-%m-%d %H:%M"),
                "type": tx_type,
                "description": FEES[tx_type]["label"],
                "amount": amount if tx_type == "DEPOSIT" else -amount,
                "fee": fee,
                "currency": account["currency"],
            }
        )
    return txs


# All accounts of a customer together, newest first.
TRANSACTIONS = {
    phone: sorted(
        (tx for acc in accounts for tx in _make_transactions(acc)),
        key=lambda tx: tx["date"],
        reverse=True,
    )
    for phone, accounts in ACCOUNTS.items()
}

# Bank -> mobile money transfers, looked up by reference.
TRANSFERS = {
    "MM240001": {"msisdn": "0770000001", "amount": 2_500.0, "currency": "LRD", "to": "0886000111", "status": "SUCCESS"},
    "MM240002": {"msisdn": "0770000001", "amount": 7_000.0, "currency": "LRD", "to": "0776000222", "status": "PENDING"},
    "MM240003": {"msisdn": "0880000002", "amount": 1_000.0, "currency": "LRD", "to": "0886000333", "status": "FAILED",
                 "reason": "Recipient wallet limit reached; amount refunded"},
    "MM240004": {"msisdn": "0770000003", "amount": 40.0, "currency": "USD", "to": "0776000444", "status": "SUCCESS"},
}
