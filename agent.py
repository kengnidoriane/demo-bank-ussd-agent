"""V1 of the agent: deliberately naive (one prompt, all tools, no limits).

Don't optimise it yet: V1 is the "before" that the traces will analyse.
"""

import os

from pydantic_ai import Agent

from tools import ALL_TOOLS, SessionDeps

MODEL = os.getenv("MODEL", "groq:openai/gpt-oss-20b")

INSTRUCTIONS = """\
You are the assistant of Demo Bank, a fictional bank in Liberia.
Customers reach you over USSD from basic phones.
- Answer in the customer's language (English or French).
- Your answer must fit on one USSD screen: 182 characters maximum, plain text, no markdown.
- Use the tools to get real data. Never invent balances, transactions or statuses.
- Always show the currency (LRD or USD) with an amount.
"""

agent = Agent(
    MODEL,
    name="Demo Bank USSD Agent",
    deps_type=SessionDeps,
    instructions=INSTRUCTIONS,
    tools=ALL_TOOLS,
    defer_model_check=True,
)
