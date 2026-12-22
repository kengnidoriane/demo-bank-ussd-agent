"""Finds the session IDs to open in Sentry for the article screenshots.

    python pick_traces.py runs/v1-....csv runs/v2-....csv

For each screenshot, prints what to search in Sentry > Explore > Traces
(environment "bench").
"""

import csv
import sys


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["elapsed_s"] = float(r["elapsed_s"])
    return rows


def show(title: str, row: dict | None, what: str) -> None:
    print(f"\n{title}")
    if row is None:
        print("  (no matching screen in this run)")
        return
    print(f"  Question : {row['question']}  ({row['elapsed_s']:.2f} s)")
    print(f"  Search   : ussd.session_id:{row['session_id']}")
    print(f"  Look for : {what}")


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("Usage: python pick_traces.py runs/v1-....csv runs/v2-....csv")
    v1, v2 = load(sys.argv[1]), load(sys.argv[2])

    slow_v1 = max((r for r in v1 if r["question"] == "What is my balance?"), key=lambda r: r["elapsed_s"], default=None)
    show("03-v1-hidden-retry.png  (V1: slow balance screen)", slow_v1,
         "open the trace; under each chat, count the POST spans; click one: status 429?")

    no_tool_v1 = next((r for r in v1 if "no_tool" in r["check_failed"]), None)
    show("05-v1-no-tool.png  (V1: answered without looking anything up)", no_tool_v1,
         "only chat spans, no execute_tool; the answer asks the customer for an id")

    fee_v2 = next((r for r in v2 if r["question"] == "Why did I pay a fee on my last ATM withdrawal?"), None)
    show("04-v2-fee-lookup.png  (V2: same kind of question, now grounded)", fee_v2,
         "chat -> execute_tool explain_fee -> chat; click execute_tool to see tx_type ATM_WITHDRAWAL")

    sessions: dict[str, list[dict]] = {}
    for r in v2:
        sessions.setdefault(r["session_id"], []).append(r)
    longest = max(sessions.values(), key=len)
    show("06-v2-conversation.png  (V2: 3-screen session, in the Conversations view)", longest[0],
         f"Explore > Agents > Conversations, session {longest[0]['session_id']} ({len(longest)} screens)")

    guard_v2 = next((r for r in v2 if r.get("route") == "guardrail_third_party"), None)
    show("07-v2-guardrail.png  (V2: question about another phone number)", guard_v2,
         "a USSD screen span with ussd.route = guardrail_third_party and no AI span at all")

    fast_v2 = next((r for r in v2 if r.get("route") == "fast_path_balance"), None)
    show("08-ussd-attributes.png  (V2: fast path balance screen)", fast_v2,
         "click the USSD screen span, type 'ussd' in the attribute search, capture the list")


if __name__ == "__main__":
    main()