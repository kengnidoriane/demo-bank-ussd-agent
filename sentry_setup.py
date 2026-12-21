"""Sentry initialisation. Call init_sentry() once, before running the agent."""

import os

import sentry_sdk
from sentry_sdk.integrations.pydantic_ai import PydanticAIIntegration

AGENT_VERSION = os.getenv("AGENT_VERSION", "v1")


def init_sentry(**extra) -> bool:
    dsn = os.getenv("SENTRY_DSN", "").strip()
    if not dsn:
        print("!! SENTRY_DSN is empty in .env: nothing will be sent to Sentry.")
    sentry_sdk.init(
        dsn=dsn or None,
        # Keep 100% of traces: we want every USSD screen in Sentry.
        traces_sample_rate=1.0,
        # One release per agent version, to compare V1 and V2 in Sentry.
        release=f"demo-bank-ussd-agent@{AGENT_VERSION}",
        environment=os.getenv("SENTRY_ENVIRONMENT", "dev"),
        # Prompts and answers are synthetic data, so we can send them.
        data_collection={"gen_ai": {"inputs": True, "outputs": True}},
        integrations=[PydanticAIIntegration()],
        **extra,
    )
    return bool(dsn)