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
