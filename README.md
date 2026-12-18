# Demo Bank USSD Agent

An AI banking assistant behind a USSD screen, traced with Sentry Agent Tracing.
Built for the DEV Sentry Agent Tracing Challenge (December 2026).

Demo Bank is fictional. All customers, accounts, transactions and transfer
references are synthetic, and the back-end latencies are simulated.

## The constraint

A USSD screen holds 182 characters and the session drops if the answer is late.
Each screen has a time budget (`LATENCY_BUDGET_S`, 5 s by default).
Every screen is one Sentry trace, and every USSD session is one Sentry conversation.

## Setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env    # Windows: copy .env.example .env
# fill SENTRY_DSN and GROQ_API_KEY in .env
python check_setup.py   # must end with 3/3
python ussd_sim.py      # interactive USSD session in the terminal
```

## Files

| File | Role |
| --- | --- |
| `bank_data.py` | Synthetic customers, accounts, transactions, transfers, fees |
| `tools.py` | The 4 tools, with simulated core banking and mobile money latencies |
| `agent.py` | The Pydantic AI agent (V1: naive on purpose) |
| `sentry_setup.py` | Sentry init with the Pydantic AI integration |
| `ussd_core.py` | One session = one conversation; one screen = one trace with USSD attributes |
| `ussd_sim.py` | Terminal USSD simulator |
| `check_setup.py` | Checks `.env`, the model and Sentry in one run |

## USSD attributes on each `USSD screen` span

`ussd.elapsed_ms`, `ussd.output_chars`, `ussd.truncated`, `ussd.within_budget`,
`ussd.error`, `ussd.input_tokens`, `ussd.output_tokens`, `ussd.model_requests`,
`ussd.tool_calls`, `ussd.session_id`, `agent.version`.
