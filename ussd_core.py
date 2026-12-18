"""The USSD layer: one session = one Sentry conversation, one screen = one trace.

handle_screen() is used by the interactive simulator (ussd_sim.py) and will be
reused by the batch runner (run of 50-80 scripted sessions, on 20 December).
"""

import os
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field

import sentry_sdk
import sentry_sdk.ai

from agent import agent
from sentry_setup import AGENT_VERSION
from tools import SessionDeps

USSD_MAX_CHARS = 182
LATENCY_BUDGET_S = float(os.getenv("LATENCY_BUDGET_S", "5"))
FALLBACK_TEXT = "Sorry, the service is unavailable. Please try again later."


@dataclass
class ScreenResult:
    answer: str
    shown: str
    elapsed_s: float
    chars: int
    truncated: bool
    within_budget: bool
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    requests: int = 0
    tool_calls: int = 0
    history: list = field(default_factory=list)


@contextmanager
def ussd_session(msisdn: str):
    """Open a USSD session. All AI spans of the session share its ID."""
    session_id = f"ussd-{uuid.uuid4().hex[:10]}"
    with sentry_sdk.new_scope():
        # The session ID becomes the conversation ID -> Conversations view in Sentry.
        sentry_sdk.ai.set_conversation_id(session_id)
        sentry_sdk.set_tag("agent.version", AGENT_VERSION)
        yield SessionDeps(msisdn=msisdn, session_id=session_id)


def handle_screen(user_text: str, deps: SessionDeps, history: list | None = None) -> ScreenResult:
    """One USSD screen: the customer's text in, one answer of 182 characters max out."""
    with sentry_sdk.start_span(
        name="USSD screen",
        attributes={
            "sentry.op": "ussd.screen",
            "ussd.session_id": deps.session_id,
            "ussd.input_chars": len(user_text),
            "ussd.latency_budget_s": LATENCY_BUDGET_S,
            "agent.version": AGENT_VERSION,
        },
    ) as span:
        start = time.perf_counter()
        error = None
        usage = None
        try:
            result = agent.run_sync(user_text, deps=deps, message_history=history or None)
            answer = result.output
            usage = result.usage
            history = result.all_messages()
        except Exception as exc:  # the customer must always get a screen
            sentry_sdk.capture_exception(exc)
            answer = FALLBACK_TEXT
            error = type(exc).__name__
        elapsed = time.perf_counter() - start

        chars = len(answer)
        truncated = chars > USSD_MAX_CHARS
        shown = answer if not truncated else answer[: USSD_MAX_CHARS - 3] + "..."
        within_budget = elapsed <= LATENCY_BUDGET_S and not truncated and error is None

        screen = ScreenResult(
            answer=answer,
            shown=shown,
            elapsed_s=elapsed,
            chars=chars,
            truncated=truncated,
            within_budget=within_budget,
            error=error,
            input_tokens=usage.input_tokens if usage else 0,
            output_tokens=usage.output_tokens if usage else 0,
            requests=usage.requests if usage else 0,
            tool_calls=usage.tool_calls if usage else 0,
            history=history or [],
        )
        # Our own USSD metrics, searchable in Sentry (Explore > Traces).
        span.set_attributes(
            {
                "ussd.elapsed_ms": round(elapsed * 1000),
                "ussd.output_chars": chars,
                "ussd.truncated": truncated,
                "ussd.within_budget": within_budget,
                "ussd.error": error or "none",
                "ussd.input_tokens": screen.input_tokens,
                "ussd.output_tokens": screen.output_tokens,
                "ussd.model_requests": screen.requests,
                "ussd.tool_calls": screen.tool_calls,
            }
        )
        return screen
