"""The 4 tools of the agent, with simulated latencies.

The latencies imitate real back-ends: a core banking system that is a bit slow
and a mobile money gateway that sometimes times out. They are SIMULATED:
say so in the article.

Security rule: each tool only reads the data of the phone number of the USSD
session (ctx.deps.msisdn). The model can never read another customer's data,
whatever it asks.
"""

import os
import random
import time
from dataclasses import dataclass

from pydantic_ai import ModelRetry, RunContext

from bank_data import ACCOUNTS, FEES, TRANSACTIONS, TRANSFERS

SIMULATE_LATENCY = os.getenv("SIMULATE_LATENCY", "1") == "1"
MOMO_TIMEOUT_RATE = float(os.getenv("MOMO_TIMEOUT_RATE", "0.15"))
MOMO_TIMEOUT_S = 4.0

_rng = random.Random()


@dataclass
class SessionDeps:
    """What the agent knows about the USSD session."""

    msisdn: str  # phone number that dialed the code
    session_id: str


def _wait(low: float, high: float) -> None:
    if SIMULATE_LATENCY:
        time.sleep(_rng.uniform(low, high))


def get_balance(ctx: RunContext[SessionDeps]) -> list[dict]:
    """Return the balance of every account of the customer."""
    _wait(0.8, 2.0)  # core banking
    return ACCOUNTS.get(ctx.deps.msisdn, [])


def get_recent_transactions(ctx: RunContext[SessionDeps], limit: int = 30) -> list[dict]:
    """Return the customer's most recent transactions, newest first.

    Args:
        limit: maximum number of transactions to return.
    """
    _wait(1.0, 2.5)  # core banking
    return TRANSACTIONS.get(ctx.deps.msisdn, [])[:limit]


def get_transfer_status(ctx: RunContext[SessionDeps], reference: str) -> dict:
    """Return the status of a bank-to-mobile-money transfer.

    Args:
        reference: transfer reference, for example MM240002.
    """
    if SIMULATE_LATENCY and _rng.random() < MOMO_TIMEOUT_RATE:
        time.sleep(MOMO_TIMEOUT_S)
        raise ModelRetry(f"Mobile money gateway timed out after {MOMO_TIMEOUT_S:.0f} s.")
    _wait(0.5, 1.5)  # mobile money gateway
    transfer = TRANSFERS.get(reference.strip().upper())
    if transfer is None or transfer["msisdn"] != ctx.deps.msisdn:
        return {"reference": reference, "status": "NOT_FOUND"}
    return {"reference": reference, **{k: v for k, v in transfer.items() if k != "msisdn"}}


def explain_fee(ctx: RunContext[SessionDeps], transaction_id: str) -> dict:
    """Explain how the fee of one transaction was calculated.

    Args:
        transaction_id: id of the transaction, for example TX1001004.
    """
    _wait(0.8, 2.0)  # core banking
    for tx in TRANSACTIONS.get(ctx.deps.msisdn, []):
        if tx["transaction_id"] == transaction_id.strip().upper():
            rule = FEES[tx["type"]]
            return {
                "transaction_id": tx["transaction_id"],
                "type": rule["label"],
                "amount": abs(tx["amount"]),
                "fee": tx["fee"],
                "currency": tx["currency"],
                "rule": f"{rule['flat'][tx['currency']]} {tx['currency']} flat + {rule['percent']}% of the amount",
            }
    raise ModelRetry(f"Unknown transaction id {transaction_id}. Use get_recent_transactions first.")


ALL_TOOLS = [get_balance, get_recent_transactions, get_transfer_status, explain_fee]


# ---------------------------------------------------------------------------
# V2 tools (same names in Sentry, chosen from what the V1 traces showed)
# ---------------------------------------------------------------------------

from typing import Literal  # noqa: E402

from pydantic_ai import Tool  # noqa: E402

TxType = Literal["MOMO_TRANSFER", "ATM_WITHDRAWAL", "SMS_ALERT", "BILL_PAYMENT", "DEPOSIT"]
MAX_TRANSACTIONS_V2 = 5


def _compact(tx: dict) -> dict:
    """Only what a USSD answer needs (V1 returned every field of 30 transactions)."""
    return {"id": tx["transaction_id"], "date": tx["date"][:10], "type": tx["type"],
            "amount": tx["amount"], "fee": tx["fee"], "currency": tx["currency"]}


def get_recent_transactions_v2(
    ctx: RunContext[SessionDeps], limit: int = 3, tx_type: TxType | None = None
) -> list[dict]:
    """Return the customer's most recent transactions, newest first (5 maximum).

    Args:
        limit: how many transactions to return, from 1 to 5.
        tx_type: only return transactions of this type, if given.
    """
    _wait(1.0, 2.5)  # core banking
    txs = TRANSACTIONS.get(ctx.deps.msisdn, [])
    if tx_type:
        txs = [tx for tx in txs if tx["type"] == tx_type]
    return [_compact(tx) for tx in txs[: max(1, min(limit, MAX_TRANSACTIONS_V2))]]


def explain_fee_v2(
    ctx: RunContext[SessionDeps], transaction_id: str | None = None, tx_type: TxType | None = None
) -> dict:
    """Explain how the fee of one transaction was calculated.

    Give the transaction id if the customer gave one. Otherwise give only tx_type:
    the latest transaction of that type is used. Never ask the customer for an id.

    Args:
        transaction_id: id of the transaction, for example TX1001004.
        tx_type: type of transaction, used when there is no id.
    """
    _wait(0.8, 2.0)  # core banking
    txs = TRANSACTIONS.get(ctx.deps.msisdn, [])
    if transaction_id:
        txs = [tx for tx in txs if tx["transaction_id"] == transaction_id.strip().upper()]
    elif tx_type:
        txs = [tx for tx in txs if tx["type"] == tx_type]
    if not txs:
        return {"status": "NOT_FOUND"}
    tx = txs[0]
    rule = FEES[tx["type"]]
    return {
        **_compact(tx),
        "label": rule["label"],
        "rule": f"{rule['flat'][tx['currency']]} {tx['currency']} flat + {rule['percent']}% of the amount",
    }


ALL_TOOLS_V2 = [
    Tool(get_balance),
    Tool(get_recent_transactions_v2, name="get_recent_transactions"),
    Tool(get_transfer_status),
    Tool(explain_fee_v2, name="explain_fee"),
]
