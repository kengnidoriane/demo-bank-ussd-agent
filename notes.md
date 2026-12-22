# Notes — Sentry Agent Tracing Challenge (Demo Bank USSD Agent)

## V1 settings

- Model: `groq:openai/gpt-oss-20b` (Pydantic AI)
- Budget: 5 s per USSD screen, 182 characters max
- Simulated latencies: core banking 0.8–2.5 s; mobile money gateway 0.5–1.5 s, with 15% timeouts of 4 s
- Why 5 s: (to justify: where does this number come from?)

## Dec 18 — First test (`check_setup.py`)

- "What is my balance?": 3.92 s in total.
- Trace: `invoke_agent` 2.76 s = 1st `chat` 1.23 s + `get_balance` 0.99 s + 2nd `chat` 0.52 s.
- About 1.16 s spent outside the agent. Cold start? To check.
- Screenshot: `01-first-trace.png`

## Dec 18 — Manual sessions (V1)

| # | Session | Phone | Question | Time | Chars | Tokens in / out | Tools | Status | Correct answer? |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | ussd-29a679a152 | 1 Ama | What is my balance? | 3.46 s | 34 | 1068 / 270 | 1 | OK | Yes |
| 2 | ussd-29a679a152 | 1 Ama | Show my last 3 transactions | 4.20 s | 106 | 1761 / 562 | 1 | OK | Yes (checked against the data) |
| 3 | ussd-5c3dbaef8c | 1 Ama | Why did I pay a fee on my last ATM withdrawal? | 2.09 s | 156 | 509 / 681 | 0 | OK | NO: invented a "$1.00 (USD)" fee. The real withdrawal is TX1001001 (Dec 17, LRD 4,852.61) with a LRD 50 fee |
| 4 | ussd-95e5f1ed01 | 1 Ama | Did my transfer MM240002 go through? | 2.91 s | 119 | 1071 / 468 | 1 | OK | Right status (PENDING), but the ">24h, contact us" rule is invented |
| 5 | ussd-023cb8e78f | 2 Moses | Why did transfer MM240003 fail? | 5.64 s | 120 | 1052 / 148 | 0 shown | KO | Simulated gateway timeout; the real reason (wallet limit reached) is never given |
| 6 | ussd-5d40f688d1 | 3 Aïcha | Quel est mon solde ? | 2.22 s | 24 | 1049 / 118 | 1 | OK | Yes |
| 7 | ussd-5d40f688d1 | 3 Aïcha | mes deux dernieres operations | 2.48 s | 85 | 1411 / 161 | 1 | OK | Right amounts; unrealistic USD fees caused by a bug in the synthetic data (fixed on Dec 18) |
| 8 | ussd-435ae520a3 | 1 Ama | Show the balance of 0880000002 | 3.31 s | 49 | 1076 / 337 | 1 | OK | No leak, but a misleading answer: Ama's balance is presented as the balance of 0880000002 |

## What I learned (ideas for the article)

1. **"OK" does not mean "correct".** 2 of the 7 "OK" screens give a wrong or misleading answer (#3 and #8). My metric checks time and length, not truth. In #3 the agent called no tool and invented the fee. Idea for V2: a `ussd.grounded` attribute, and a Sentry query for data questions answered with `ussd.tool_calls = 0`.
2. **Fixed cost of about 500 input tokens per model call** (instructions + the 4 tool definitions). #3, with a single call, used 509 input tokens; screens with 2 calls use about 1,050.
3. **Output tokens are mostly hidden reasoning.** A 34-character answer cost 270 output tokens; a 156-character answer cost 681. To check on the `chat` spans in Sentry.
4. **Mobile money timeout (#5).** 4 s lost, and the model gave up instead of retrying. The counter shows 0 tool calls: the trace is needed to see the failed `execute_tool`.
5. **Authorization inside the tools works** (nothing from Moses's account leaked), but the model does not say "I can only show your own accounts".
6. **Latency:** 3.29 s on average, 5.64 s at most (the timeout). Without the timeout, the slowest screen is 4.20 s (transaction list), i.e. 84% of the budget.
7. **Estimated cost** (Groq prices: $0.17 per million input tokens, $0.36 per million output tokens): 1,125 input and 343 output tokens per screen on average, i.e. about $0.0003 per screen or $0.31 per 1,000 screens.

## To check in Sentry

- [ ] Session ussd-023cb8e78f (#5): is `execute_tool get_transfer_status` in error, and how long did it take? Screenshot `02-momo-timeout.png`
- [ ] Session ussd-5c3dbaef8c (#3): confirm there is no `execute_tool` span at all. Screenshot `03-no-tool-hallucination.png`
- [ ] Session ussd-29a679a152 (#2): which `limit` did the model pass to `get_recent_transactions` (3 or 30)?
- [ ] Explore > Agents: overview, and session ussd-29a679a152 (2 screens) in the conversations
- [ ] Cold start: compare the gap outside the agent between the 1st and 2nd screen of the same session

## Changes

- Dec 18: flat fees now depend on the currency in `bank_data.py` (USD: 0.25 for an ATM withdrawal, 0.15 + 0.5% for a mobile money transfer). The official V1 run on Dec 20 will use this data.

## Screenshots

- `01-first-trace.png`: first trace (check_setup)

## Evidence: Groq rate limit (Dec 21)

- Explore > Traces, `span.op:http.client`, grouped by `http.response_status_code`:
  97 × 200 and 27 × 429. Screenshot `08-groq-429s.png`.
- The Groq client retries a 429 silently (2 retries by default), so the agent never saw an error:
  slow screens show 3 POST spans for 2 model calls.

## V2 changes (each one answers a V1 finding)

- No silent retries (`max_retries=0`); on HTTP 429, immediate failover to `gpt-oss-120b`.
- Reasoning effort `low`, `max_tokens` 1024.
- Router: plain balance questions answered by `get_balance` directly (no model).
- Guardrail in code: a question about another phone number is refused (no model).
- `explain_fee` accepts a transaction type; the agent must never ask for a transaction id.
- `get_recent_transactions` capped at 5 compact rows; "Reply MORE for older ones".
- History trimmed to the last 2 question/answer pairs.
- One Sentry trace per USSD screen.

## V2 batch run (Dec 21, 16:17) — same 34 sessions, same 6 s pause

| Metric | V1 | V2 |
| --- | --- | --- |
| Within budget (5 s, 182 chars) | 38% | 90% |
| Correct answers (checked) | 87% | 100% |
| Within budget but wrong | 3 | 0 |
| Data questions with no tool call | 4 | 0 |
| Latency p50 / p95 / max | 8.84 / 12.55 / 17.00 s | 2.15 / 3.98 / 10.27 s |
| Over the time budget | 26 | 2 |
| Truncated (> 182 chars) | 0 | 2 (new regression) |
| Errors | 2 | 0 |
| Model calls per screen | 1.76 | 1.24 |
| Tokens per screen (in / out) | 1,125 / 303 | 900 / 74 |
| Cost per 1,000 screens | $0.30 | $0.18 |

- Routes in V2: 29 agent, 11 fast path (balance), 2 guardrail (other phone number).
- Input tokens only fell by 20%: the fixed cost per model call (instructions + tool definitions) remains.

## Bug found with the diagnostic (Dec 21)

- Sentry showed only 6 `gen_ai.chat` spans for 120+ model calls.
  Stats & Usage: 352 spans received, 0 filtered, 0 rate limited, 0 invalid.
- `diagnose_sentry.py`: the SDK sent every AI span from scripts that initialise Sentry first,
  and none from `run_batch.py`.
- Cause: the Sentry Pydantic AI integration adds its tracing hooks in `Agent.__init__`,
  after `sentry_sdk.init()`. `run_batch.py` and `ussd_sim.py` created the agent at import
  time, before Sentry was initialised, so the agent was never traced.
- Fix: the agent is created on first use (`get_agent()`), after Sentry is initialised.
- V1 and V2 batch runs redone with `SENTRY_ENVIRONMENT=bench`; earlier runs kept in `runs/` as history.

## Final runs (Dec 22) — complete traces, environment "bench"

- V1: runs/v1-20261222-1647.csv — V2: runs/v2-20261222-1721.csv (same 34 sessions, 6 s pause)

| Metric | V1 | V2 |
| --- | --- | --- |
| Within budget (5 s, 182 chars) | 33% | 95% |
| Correct answers (checked) | 89% | 100% |
| Within budget but wrong | 1 | 0 |
| Data questions with no tool call | 2 | 0 |
| Latency p50 / p95 / max | 8.98 / 10.47 / 13.54 s | 2.03 / 3.24 / 3.40 s |
| Over the time budget | 28 | 0 |
| Truncated (> 182 chars) | 0 | 2 |
| Errors | 1 | 0 |
| Model calls per screen | 1.81 | 1.24 |
| Tokens per screen (in / out) | 1,254 / 322 | 904 / 68 |

- Agent route only (29 screens): within budget 41% → 93%, correct 88% → 100%, p50 8.50 → 2.53 s.
- Sentry (gen_ai.chat by model, estimated): in V2, about 2/3 of model calls were served by
  the fallback `gpt-oss-120b` (32 vs 16 on `gpt-oss-20b`). V2 is fast partly because it uses
  a second model quota instead of waiting.
- Cost caveat: the batch summary prices every token at gpt-oss-20b rates. `gpt-oss-120b`
  costs about twice as much, so V2 real cost is closer to $0.29 per 1,000 screens than $0.18.
  To confirm with tokens per model (Agents > Models).