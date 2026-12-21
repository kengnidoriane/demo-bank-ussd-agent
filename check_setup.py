"""Quick check: .env, model access and Sentry, in one command.

    python check_setup.py
"""

import os
import sys

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
os.environ.setdefault("SENTRY_AGENT_HINTS", "0")

import sentry_sdk  # noqa: E402

from sentry_setup import init_sentry  # noqa: E402

problems = []
if not os.getenv("SENTRY_DSN", "").strip():
    problems.append("SENTRY_DSN is empty (Sentry > Settings > Projects > your project > Client Keys (DSN)).")
model = os.getenv("MODEL", "groq:openai/gpt-oss-20b")
if model.startswith("groq:") and not os.getenv("GROQ_API_KEY", "").strip():
    problems.append("GROQ_API_KEY is empty (console.groq.com > API Keys).")
if problems:
    print("Fix these lines in .env first:")
    for p in problems:
        print(" -", p)
    sys.exit(1)

init_sentry()
print(f"1/3 .env OK, model = {model}")

sentry_sdk.capture_message("Demo Bank USSD agent: Sentry is connected")
print("2/3 Test message sent to Sentry (Issues).")

from ussd_core import handle_screen, ussd_session  # noqa: E402

with ussd_session("0770000001") as deps:
    screen = handle_screen("What was my last deposit?", deps)
print(f"3/3 Agent answered in {screen.elapsed_s:.2f} s ({screen.chars} chars, error={screen.error}):")
print("   ", screen.answer)

sentry_sdk.flush(timeout=10)
print("\nAll good if 3/3 shows a real deposit (amount and date). Open Sentry > Explore > Agents.")
