# Demo Bank USSD Agent

An AI banking assistant that has to answer on a basic phone: one USSD screen of 182 characters,
and only a few seconds before the session drops. Every screen is traced with
[Sentry Agent Tracing](https://docs.sentry.io/platforms/python/agent-tracing/) to see where the time,
the tokens and the money go, and what goes wrong.

Built for the DEV Sentry Agent Tracing Challenge (December 2026). Article: *link coming soon*.

> **Demo Bank is fictional** and not affiliated with any real bank. All customers, accounts,
> transactions and transfer references are synthetic, and the back-end latencies are simulated.

## Why USSD

USSD (`*123#`) works on any phone, without internet or a smartphone. It comes with two hard limits:

- about **182 characters** per screen;
- a session that **drops** when the answer arrives too late.

So for this agent, a slow or verbose answer is not just more expensive: it is a failed screen.
Each screen gets a time budget (`LATENCY_BUDGET_S`, 5 s by default).

## How it works

```
Customer on USSD
  └─ USSD screen                      one trace per screen, with ussd.* attributes
       └─ invoke_agent                Pydantic AI agent "Demo Bank USSD Agent"
            ├─ chat                   gpt-oss-20b on Groq
            ├─ execute_tool           get_balance | get_recent_transactions
            │                         get_transfer_status | explain_fee
            └─ chat                   final answer (182 characters max)
```

- One USSD session = one Sentry conversation (`gen_ai.conversation.id` = session ID).
- One USSD screen = one trace, with custom `ussd.*` attributes.
- The tools only read the data of the phone number that dialed the code. Authorization lives in the code, not in the prompt.

## Stack

- Python 3.10+
- [Pydantic AI](https://ai.pydantic.dev/) as the agent harness
- `openai/gpt-oss-20b`, an open-weight model, served by [Groq](https://console.groq.com/)
- Sentry Python SDK 3.x with the Pydantic AI integration

## Quick start

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # Windows: copy .env.example .env
# fill SENTRY_DSN and GROQ_API_KEY in .env
python check_setup.py   # must end with 3/3
python ussd_sim.py      # interactive USSD session in the terminal
```

## What gets traced

Automatically, by the Sentry Pydantic AI integration: agent runs, model calls (model, input and
output tokens, prompts and answers) and tool calls.

Added by this project, on each `USSD screen` span:

| Attribute | Meaning |
| --- | --- |
| `ussd.elapsed_ms` | Time the customer waited for the screen |
| `ussd.output_chars` | Length of the answer |
| `ussd.truncated` | Answer longer than 182 characters |
| `ussd.within_budget` | On time, not truncated, no error |
| `ussd.error` | Error type, or `none` |
| `ussd.input_tokens`, `ussd.output_tokens` | Tokens used for the screen |
| `ussd.model_requests`, `ussd.tool_calls` | Model calls and tool calls for the screen |
| `ussd.session_id`, `agent.version` | USSD session and agent version (`v1`, `v2`) |

## Project status

- [x] V1: naive baseline (one prompt, all tools, no limits), traced
- [ ] V2: fixes chosen from what the traces show
- [ ] Before/after comparison on the same scripted sessions

## Files

| File | Role |
| --- | --- |
| `bank_data.py` | Synthetic customers, accounts, transactions, transfers and fees |
| `tools.py` | The 4 tools, with simulated core banking and mobile money latencies |
| `agent.py` | The Pydantic AI agent (V1 is naive on purpose) |
| `sentry_setup.py` | Sentry initialisation with the Pydantic AI integration |
| `ussd_core.py` | One session = one conversation; one screen = one trace with `ussd.*` attributes |
| `ussd_sim.py` | Terminal USSD simulator |
| `check_setup.py` | Checks `.env`, the model and Sentry in one run |
| `NOTES.md` | Working notes: measurements, findings, what to check in Sentry |

## License

[MIT](LICENSE)