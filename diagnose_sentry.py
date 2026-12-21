"""Diagnostic: does the SDK send the AI spans, and does Sentry accept them?

    python diagnose_sentry.py

Runs 3 agent screens in one session (environment "diag" in Sentry), counts every
span the SDK sends, by type, and prints Sentry's HTTP answer for each envelope:
200 = accepted, 413 = envelope too large, 429 = rate limited by Sentry.
"""

import os
from collections import Counter

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
os.environ.setdefault("SENTRY_AGENT_HINTS", "0")
os.environ["SENTRY_ENVIRONMENT"] = "diag"

import sentry_sdk  # noqa: E402
from sentry_sdk.transport import HttpTransport  # noqa: E402

from sentry_setup import init_sentry  # noqa: E402

SENT = Counter()
ANSWERS: list[str] = []


def _ops(envelope) -> tuple[Counter, int]:
    ops: Counter = Counter()
    for item in envelope.items:
        payload = item.payload.json if item.payload.json is not None else {}
        if item.type == "span":
            for span in payload.get("items", [payload]):
                value = (span.get("attributes") or {}).get("sentry.op")
                ops[value.get("value") if isinstance(value, dict) else value] += 1
        else:
            ops[f"[{item.type}]"] += 1
    return ops, len(envelope.serialize())


class DiagTransport(HttpTransport):
    def capture_envelope(self, envelope):
        ops, _ = _ops(envelope)
        SENT.update(ops)
        return super().capture_envelope(envelope)

    def _handle_response(self, response, envelope):
        if envelope is not None:
            ops, size = _ops(envelope)
            ANSWERS.append(f"HTTP {response.status} | {size / 1024:.0f} KB | {dict(ops)}")
        return super()._handle_response(response, envelope)


def main() -> None:
    if not init_sentry(transport=DiagTransport):
        return
    from ussd_core import handle_screen, ussd_session

    with ussd_session("0770000001") as deps:
        history = None
        for question in ["What was my last deposit?", "Show my last 3 transactions", "Why did I pay a fee on my last ATM withdrawal?"]:
            screen = handle_screen(question, deps, history)
            history = screen.history
            print(f"{screen.elapsed_s:5.2f} s | {screen.route} | {question} -> {screen.answer[:70]}")
        print(f"\nSession ID: {deps.session_id}")
    sentry_sdk.flush(timeout=20)

    print("\nSpans SENT by the SDK, by type:")
    for op, count in sorted(SENT.items(), key=lambda x: str(x[0])):
        print(f"  {op}: {count}")
    print("\nSentry's answers (one line per envelope):")
    for line in ANSWERS or ["  (no answer recorded)"]:
        print("  " + line)


if __name__ == "__main__":
    main()