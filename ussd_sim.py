"""Interactive USSD simulator in the terminal.

    python ussd_sim.py

Dial the code, choose a test phone number, type short questions.
0 ends the session (and sends everything to Sentry).
"""

import os
import textwrap

from dotenv import load_dotenv

load_dotenv()  # before the other imports: they read .env
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
os.environ.setdefault("SENTRY_AGENT_HINTS", "0")

import sentry_sdk  # noqa: E402

from bank_data import CUSTOMERS  # noqa: E402
from sentry_setup import init_sentry  # noqa: E402
from ussd_core import LATENCY_BUDGET_S, RateLimited, ussd_session, handle_screen  # noqa: E402

WIDTH = 30


def show_screen(text: str) -> None:
    lines = []
    for paragraph in text.split("\n"):
        lines.extend(textwrap.wrap(paragraph, WIDTH) or [""])
    print("+" + "-" * (WIDTH + 2) + "+")
    for line in lines:
        print(f"| {line:<{WIDTH}} |")
    print("+" + "-" * (WIDTH + 2) + "+")


def choose_phone() -> str:
    print("Test phone numbers:")
    phones = list(CUSTOMERS)
    for i, phone in enumerate(phones, 1):
        print(f"  {i}. {phone} ({CUSTOMERS[phone]['name']})")
    choice = input("Choose 1-3 [1]: ").strip() or "1"
    return phones[int(choice) - 1] if choice.isdigit() and 1 <= int(choice) <= len(phones) else phones[0]


def main() -> None:
    init_sentry()
    code = input("Dial a USSD code [*123#]: ").strip() or "*123#"
    msisdn = choose_phone()

    with ussd_session(msisdn) as deps:
        print(f"\nSession {deps.session_id} opened on {code} from {msisdn}\n")
        history = None
        show_screen("Demo Bank\nAsk your question.\n0 = exit")
        while True:
            text = input("> ").strip()
            if text in ("", "0"):
                break
            try:
                screen = handle_screen(text, deps, history)
            except RateLimited:
                print("  [Groq rate limit reached: wait one minute, then ask again]")
                continue
            history = screen.history
            show_screen(screen.shown + "\n0 = exit")
            status = "OK" if screen.within_budget else "KO"
            print(
                f"  [{screen.elapsed_s:.2f} s / budget {LATENCY_BUDGET_S:.0f} s | {screen.chars} chars"
                f"{' TRUNCATED' if screen.truncated else ''} | tokens {screen.input_tokens} in"
                f" / {screen.output_tokens} out | {screen.tool_calls} tool calls | {screen.route} | {status}"
                f"{' | error ' + screen.error if screen.error else ''}]"
            )

    print("\nSession closed. Sending traces to Sentry...")
    sentry_sdk.flush(timeout=10)
    print("Done. Check Sentry > Dashboards > AI Agents in a minute.")


if __name__ == "__main__":
    main()
