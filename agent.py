"""The agent, in two versions selected by AGENT_VERSION in .env.

V1: deliberately naive (one prompt, all tools, no limits). Kept as is, so the
    "before" can be replayed at any time.
V2: changes chosen from what the V1 traces showed (see NOTES.md).
"""

import os

import sentry_sdk
from pydantic_ai import Agent

from tools import ALL_TOOLS, ALL_TOOLS_V2, SessionDeps

VERSION = os.getenv("AGENT_VERSION", "v1")
MODEL = os.getenv("MODEL", "groq:openai/gpt-oss-20b")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "groq:openai/gpt-oss-120b")

INSTRUCTIONS = """\
You are the assistant of Demo Bank, a fictional bank in Liberia.
Customers reach you over USSD from basic phones.
- Answer in the customer's language (English or French).
- Your answer must fit on one USSD screen: 182 characters maximum, plain text, no markdown.
- Use the tools to get real data. Never invent balances, transactions or statuses.
- Always show the currency (LRD or USD) with an amount.
"""

INSTRUCTIONS_V2 = INSTRUCTIONS + """\
- Never ask the customer for a transaction id: look it up (explain_fee accepts a transaction type).
- If asked for many transactions, show the last 3 and add "Reply MORE for older ones".
- You can only talk about the accounts of this customer.
"""


def _v2_model():
    """Groq without silent retries, and a second model to fail over to.

    V1 traces: 27 HTTP 429 answers from Groq, each silently retried by the Groq
    client (up to 2 retries), adding about 6 s to a screen. On USSD, waiting is
    a failure: V2 switches to the fallback model at once instead.
    """
    if not MODEL.startswith("groq:"):
        return MODEL
    from groq import AsyncGroq
    from pydantic_ai.models.fallback import FallbackModel
    from pydantic_ai.models.groq import GroqModel
    from pydantic_ai.providers.groq import GroqProvider

    provider = GroqProvider(groq_client=AsyncGroq(api_key=os.getenv("GROQ_API_KEY"), max_retries=0))
    primary = GroqModel(MODEL.removeprefix("groq:"), provider=provider)
    fallback = GroqModel(FALLBACK_MODEL.removeprefix("groq:"), provider=provider)
    return FallbackModel(primary, fallback)


def _build_agent() -> Agent:
    if VERSION == "v1":
        return Agent(
            MODEL,
            name="Demo Bank USSD Agent",
            deps_type=SessionDeps,
            instructions=INSTRUCTIONS,
            tools=ALL_TOOLS,
            defer_model_check=True,
        )
    return Agent(
        _v2_model(),
        name="Demo Bank USSD Agent",
        deps_type=SessionDeps,
        instructions=INSTRUCTIONS_V2,
        tools=ALL_TOOLS_V2,
        # V1 traces: 300+ output tokens for a 40-character answer (hidden reasoning),
        # and two runs that hit the output token limit after ~12.7 s.
        model_settings={"groq_reasoning_effort": "low", "max_tokens": 1024},
        defer_model_check=True,
    )


_agent: Agent | None = None


def get_agent() -> Agent:
    """Create the agent on first use, never at import time.

    The Sentry Pydantic AI integration adds its tracing hooks inside Agent.__init__,
    once sentry_sdk.init() has run. An agent created before sentry_sdk.init() is
    never traced: no invoke_agent, chat or execute_tool spans. That is what happened
    in the first batch runs, where the agent was created when ussd_core was imported.
    """
    global _agent
    if _agent is None:
        if not sentry_sdk.get_client().is_active():
            print("!! Sentry is not initialised yet: this agent will not be traced.")
        _agent = _build_agent()
    return _agent
