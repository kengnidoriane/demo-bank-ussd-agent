"""The USSD layer: one session = one Sentry conversation, one screen = one trace.

handle_screen() is used by the interactive simulator (ussd_sim.py) and by the
batch runner (run_batch.py).

V2 adds a router in front of the agent:
- guardrail: a question about another phone number is refused in code, without the model;
- fast path: a plain balance question is answered by the get_balance tool directly;
- everything else goes to the agent, with a trimmed history.
"""

import os
import re
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Callable

import sentry_sdk
import sentry_sdk.ai
import sentry_sdk.traces
from pydantic_ai.exceptions import FallbackExceptionGroup, ModelHTTPError, ModelRateLimitError
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, UserPromptPart

import tools
from agent import VERSION, get_agent
from sentry_setup import AGENT_VERSION
from tools import SessionDeps

USSD_MAX_CHARS = 182
LATENCY_BUDGET_S = float(os.getenv("LATENCY_BUDGET_S", "5"))
FALLBACK_TEXT = "Sorry, the service is unavailable. Please try again later."
HISTORY_SCREENS_V2 = 2  # previous screens kept as plain question/answer pairs

PHONE_RE = re.compile(r"\b0\d{9}\b")
BALANCE_RE = re.compile(r"\b(balance|solde)\b", re.IGNORECASE)
OTHER_INTENT_RE = re.compile(
    r"transaction|transfer|transfert|fee|frais|deposit|d[ée]p[ôo]t|op[ée]ration|last|derni|usd|lrd|every|all|tous|toutes",
    re.IGNORECASE,
)
FRENCH_RE = re.compile(r"\b(solde|quel|quelle|mon|mes|stp|donne|moi|pourquoi|combien)\b", re.IGNORECASE)


class RateLimited(Exception):
    """The model provider refused the call (HTTP 429). Not an agent failure: wait and retry."""

    def __init__(self, retry_after: float | None = None):
        super().__init__("Model provider rate limit reached")
        self.retry_after = retry_after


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
    tool_calls: int = 0  # tool calls the model attempted, failed ones included
    tools_used: list[str] = field(default_factory=list)
    route: str = "agent"
    history: list = field(default_factory=list)
    checks: dict = field(default_factory=dict)  # filled by the batch runner


@contextmanager
def ussd_session(msisdn: str):
    """Open a USSD session. All AI spans of the session share its ID."""
    session_id = f"ussd-{uuid.uuid4().hex[:10]}"
    with sentry_sdk.new_scope():
        # The session ID becomes the conversation ID -> Conversations view in Sentry.
        sentry_sdk.ai.set_conversation_id(session_id)
        sentry_sdk.set_tag("agent.version", AGENT_VERSION)
        yield SessionDeps(msisdn=msisdn, session_id=session_id)


def _is_rate_limit(exc: BaseException) -> bool:
    if isinstance(exc, FallbackExceptionGroup):
        return all(_is_rate_limit(e) for e in exc.exceptions)
    if isinstance(exc, ModelRateLimitError):
        return True
    return isinstance(exc, ModelHTTPError) and exc.status_code == 429


def _route(text: str, deps: SessionDeps) -> str:
    if VERSION == "v1":
        return "agent"
    if any(number != deps.msisdn for number in PHONE_RE.findall(text)):
        return "guardrail_third_party"
    if BALANCE_RE.search(text) and not OTHER_INTENT_RE.search(text) and len(text) <= 40:
        return "fast_path_balance"
    return "agent"


def _money(amount: float, french: bool) -> str:
    text = f"{amount:,.2f}"
    return text.replace(",", " ").replace(".", ",") if french else text


def _fast_balance(deps: SessionDeps, french: bool) -> str:
    with sentry_sdk.start_span(name="get_balance (direct)", attributes={"sentry.op": "ussd.direct_tool"}):
        accounts = tools.get_balance(SimpleNamespace(deps=deps))
    parts = [f"{acc['currency']} {_money(acc['balance'], french)}" for acc in accounts]
    return ("Votre solde : " if french else "Your balance: ") + " | ".join(parts)


def _guardrail_text(french: bool) -> str:
    if french:
        return "Pour votre sécurité, je ne peux afficher que les comptes de ce téléphone."
    return "For your security, I can only show the accounts of the phone you are using."


def _trimmed_history(history: list | None, text: str, answer: str) -> list:
    """V2: keep the last screens as plain question/answer pairs (no tool calls or results)."""
    history = list(history or [])
    history += [ModelRequest(parts=[UserPromptPart(content=text)]), ModelResponse(parts=[TextPart(content=answer)])]
    return history[-2 * HISTORY_SCREENS_V2:]


def handle_screen(
    user_text: str,
    deps: SessionDeps,
    history: list | None = None,
    evaluate: Callable[[ScreenResult], dict] | None = None,
) -> ScreenResult:
    """One USSD screen: the customer's text in, one answer of 182 characters max out.

    `evaluate` (optional) checks the answer against the expected facts and returns
    attributes such as {"ussd.correct": False, "ussd.check_failed": "..."}.
    """
    # Each USSD screen starts its own trace (otherwise a whole batch run shares one trace).
    sentry_sdk.traces.new_trace()
    route = _route(user_text, deps)
    with sentry_sdk.start_span(
        name="USSD screen",
        attributes={
            "sentry.op": "ussd.screen",
            "ussd.session_id": deps.session_id,
            "ussd.input_chars": len(user_text),
            "ussd.latency_budget_s": LATENCY_BUDGET_S,
            "ussd.route": route,
            "agent.version": AGENT_VERSION,
        },
    ) as span:
        start = time.perf_counter()
        error = None
        usage = None
        tools_used: list[str] = []
        french = bool(FRENCH_RE.search(user_text))
        if route == "guardrail_third_party":
            answer = _guardrail_text(french)
        elif route == "fast_path_balance":
            answer = _fast_balance(deps, french)
            tools_used = ["get_balance"]
        else:
            try:
                result = get_agent().run_sync(user_text, deps=deps, message_history=history or None)
                answer = result.output
                usage = result.usage
                tools_used = [
                    part.tool_name
                    for message in result.new_messages()
                    if isinstance(message, ModelResponse)
                    for part in message.parts
                    if isinstance(part, ToolCallPart)
                ]
                if VERSION == "v1":
                    history = result.all_messages()
            except Exception as exc:  # the customer must always get a screen
                if _is_rate_limit(exc):
                    span.set_attribute("ussd.error", "rate_limited")
                    raise RateLimited(getattr(exc, "retry_after", None)) from exc
                sentry_sdk.capture_exception(exc)
                answer = FALLBACK_TEXT
                error = type(exc).__name__
        if VERSION != "v1":
            history = _trimmed_history(history, user_text, answer)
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
            tool_calls=len(tools_used),
            tools_used=tools_used,
            route=route,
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
                "ussd.tools_used": ",".join(tools_used) or "none",
            }
        )
        if evaluate is not None:
            screen.checks = evaluate(screen)
            span.set_attributes(screen.checks)
        return screen
