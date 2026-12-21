"""Batch run: plays every scripted session of scenarios.py, checks each answer,
sends everything to Sentry and writes a CSV + a summary in runs/.

    python run_batch.py

Run it once with AGENT_VERSION=v1 (before), later with AGENT_VERSION=v2 (after).
"""

import csv
import os
import statistics
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")
os.environ.setdefault("SENTRY_AGENT_HINTS", "0")

import sentry_sdk  # noqa: E402

from scenarios import SCENARIOS  # noqa: E402
from sentry_setup import AGENT_VERSION, init_sentry  # noqa: E402
from ussd_core import LATENCY_BUDGET_S, RateLimited, ScreenResult, handle_screen, ussd_session  # noqa: E402

PAUSE_S = float(os.getenv("BATCH_PAUSE_S", "6"))  # free Groq plan: stay under the rate limits
ROUNDS = int(os.getenv("BATCH_ROUNDS", "1"))
PRICE_IN = float(os.getenv("PRICE_IN_PER_M", "0.17"))  # USD per million input tokens (Groq gpt-oss-20b)
PRICE_OUT = float(os.getenv("PRICE_OUT_PER_M", "0.36"))  # USD per million output tokens


def _normalize(text: str) -> tuple[str, str, str]:
    t = text.lower().replace("\u00a0", " ").replace("\u202f", " ")
    return t, t.replace(" ", "").replace(",", ""), t.replace(" ", "").replace(",", ".")


def make_evaluator(check: dict):
    def evaluate(screen: ScreenResult) -> dict:
        if not check:
            return {"ussd.checked": False}
        failed = []
        # Check what the customer actually sees: a truncated answer loses its end.
        t, a, b = _normalize(screen.shown)
        tools = check.get("tools_any")
        if tools and not set(tools) & set(screen.tools_used):
            failed.append("no_tool")
        for value in check.get("include", []):
            if value not in a and value not in b:
                failed.append(f"missing:{value}")
        words = check.get("include_any")
        if words and not any(w in t for w in words):
            failed.append("missing_word")
        for value in check.get("exclude", []):
            v = value.lower()
            if v in t or v in a or v in b:
                failed.append(f"forbidden:{value}")
        return {"ussd.checked": True, "ussd.correct": not failed, "ussd.check_failed": "; ".join(failed) or "none"}

    return evaluate


def run_screen(text: str, deps, history, check: dict) -> ScreenResult:
    for attempt in range(5):
        try:
            return handle_screen(text, deps, history, evaluate=make_evaluator(check))
        except RateLimited as exc:
            wait = exc.retry_after or 60
            print(f"    Groq rate limit: waiting {wait:.0f} s (attempt {attempt + 1}/5)")
            time.sleep(wait)
    raise RuntimeError("Still rate limited after 5 attempts: increase BATCH_PAUSE_S in .env")


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    k = (len(values) - 1) * p
    low, high = int(k), min(int(k) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (k - low)


def summarize(rows: list[dict]) -> str:
    n = len(rows)
    lat = [r["elapsed_s"] for r in rows]
    checked = [r for r in rows if r["checked"]]
    correct = [r for r in checked if r["correct"]]
    ok_but_wrong = [r for r in checked if r["within_budget"] and not r["correct"]]
    ungrounded = [r for r in checked if "no_tool" in r["check_failed"]]
    avg_in = statistics.mean(r["input_tokens"] for r in rows)
    avg_out = statistics.mean(r["output_tokens"] for r in rows)
    cost = (avg_in * PRICE_IN + avg_out * PRICE_OUT) / 1_000_000
    errors = Counter(r["error"] for r in rows if r["error"])

    def pct(part: int, whole: int) -> str:
        return f"{part}/{whole} ({100 * part / whole:.0f}%)" if whole else "n/a"

    lines = [
        f"# Batch run — agent {AGENT_VERSION} — {datetime.now():%Y-%m-%d %H:%M}",
        "",
        f"- Screens: {n} (sessions: {len({r['session_id'] for r in rows})}), budget {LATENCY_BUDGET_S:.0f} s / 182 chars",
        f"- Within budget: {pct(sum(r['within_budget'] for r in rows), n)}",
        f"- Correct (checked screens): {pct(len(correct), len(checked))}",
        f"- Within budget BUT wrong: {pct(len(ok_but_wrong), len(checked))}",
        f"- Data questions answered without any tool call: {pct(len(ungrounded), len(checked))}",
        f"- Latency: p50 {percentile(lat, 0.5):.2f} s, p95 {percentile(lat, 0.95):.2f} s, max {max(lat):.2f} s",
        f"- Over the time budget: {pct(sum(r['elapsed_s'] > LATENCY_BUDGET_S for r in rows), n)}",
        f"- Truncated (> 182 chars): {pct(sum(r['truncated'] for r in rows), n)}",
        f"- Errors: {dict(errors) or 'none'}",
        f"- Routes: {dict(Counter(r['route'] for r in rows))}",
        f"- Tokens per screen: {avg_in:.0f} in / {avg_out:.0f} out on average",
        f"- Model calls per screen: {statistics.mean(r['model_requests'] for r in rows):.2f}; "
        f"tool calls per screen: {statistics.mean(r['tool_calls'] for r in rows):.2f}",
        f"- Estimated cost: ${cost:.5f} per screen, ${cost * 1000:.2f} per 1,000 screens "
        f"(${PRICE_IN}/M in, ${PRICE_OUT}/M out)",
        "",
        "## Within budget but wrong (find them in Sentry by session ID)",
        "",
    ]
    for r in ok_but_wrong[:10]:
        lines.append(f"- {r['session_id']} | \"{r['question']}\" | {r['check_failed']} | answer: \"{r['answer'][:120]}\"")
    if not ok_but_wrong:
        lines.append("- none")
    return "\n".join(lines) + "\n"


def main() -> None:
    init_sentry()
    total = ROUNDS * sum(len(s["screens"]) for s in SCENARIOS)
    print(f"Agent {AGENT_VERSION}: {total} screens, pause {PAUSE_S:.0f} s "
          f"-> about {total * (PAUSE_S + 4) / 60:.0f} min. Ctrl+C to stop.\n")

    rows: list[dict] = []
    done = 0
    for rnd in range(1, ROUNDS + 1):
        for scenario in SCENARIOS:
            with ussd_session(scenario["phone"]) as deps:
                history = None
                for screen_no, (text, check) in enumerate(scenario["screens"], 1):
                    screen = run_screen(text, deps, history, check)
                    history = screen.history
                    done += 1
                    checks = screen.checks
                    verdict = "n/a" if not checks.get("ussd.checked") else ("correct" if checks["ussd.correct"] else "WRONG")
                    print(f"[{done}/{total}] {deps.session_id} {screen.elapsed_s:5.2f} s "
                          f"{'OK' if screen.within_budget else 'KO'} {verdict:<7} {screen.route:<22} | {text}")
                    rows.append({
                        "round": rnd,
                        "session_id": deps.session_id,
                        "phone": scenario["phone"],
                        "screen_no": screen_no,
                        "question": text,
                        "answer": screen.answer,
                        "elapsed_s": round(screen.elapsed_s, 3),
                        "chars": screen.chars,
                        "truncated": screen.truncated,
                        "within_budget": screen.within_budget,
                        "error": screen.error or "",
                        "input_tokens": screen.input_tokens,
                        "output_tokens": screen.output_tokens,
                        "model_requests": screen.requests,
                        "tool_calls": screen.tool_calls,
                        "tools_used": ",".join(screen.tools_used),
                        "checked": bool(checks.get("ussd.checked")),
                        "correct": bool(checks.get("ussd.correct", False)),
                        "check_failed": checks.get("ussd.check_failed", ""),
                        "route": screen.route,
                    })
                    time.sleep(PAUSE_S)

    sentry_sdk.flush(timeout=15)
    out_dir = Path("runs")
    out_dir.mkdir(exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    csv_path = out_dir / f"{AGENT_VERSION}-{stamp}.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary = summarize(rows)
    (out_dir / f"{AGENT_VERSION}-{stamp}-summary.md").write_text(summary, encoding="utf-8")
    print("\n" + summary)
    print(f"Saved: {csv_path} and its -summary.md")


if __name__ == "__main__":
    main()