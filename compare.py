"""Before/after tables from two batch runs.

    python compare.py runs/v1-20261221-1513.csv runs/v2-YYYYMMDD-HHMM.csv

Table 1: all screens.
Table 2 (fair comparison): only the questions that V2 still sends to the model,
compared with the same questions in V1. Screens answered by the V2 router
(fast path, guardrail) are left out of both columns.

Prints Markdown tables (ready for the article) and saves them in runs/.
"""

import csv
import statistics
import sys
from pathlib import Path

PRICE_IN, PRICE_OUT = 0.17, 0.36  # USD per million tokens (Groq gpt-oss-20b)
BUDGET_S = 5.0


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["elapsed_s"] = float(r["elapsed_s"])
        for key in ("input_tokens", "output_tokens", "model_requests", "tool_calls"):
            r[key] = int(r[key])
        for key in ("truncated", "within_budget", "checked", "correct"):
            r[key] = r[key] == "True"
    return rows


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    k = (len(values) - 1) * p
    low, high = int(k), min(int(k) + 1, len(values) - 1)
    return values[low] + (values[high] - values[low]) * (k - low)


def _share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.0f}%" if whole else "n/a"


def metrics(rows: list[dict]) -> dict:
    n = len(rows)
    checked = [r for r in rows if r["checked"]]
    lat = [r["elapsed_s"] for r in rows]
    avg_in = statistics.mean(r["input_tokens"] for r in rows)
    avg_out = statistics.mean(r["output_tokens"] for r in rows)
    return {
        "Screens": f"{n}",
        "Within budget (5 s, 182 chars)": _share(sum(r["within_budget"] for r in rows), n),
        "Correct answers (checked)": _share(sum(r["correct"] for r in checked), len(checked)),
        "Within budget but wrong": f"{sum(r['within_budget'] and not r['correct'] for r in checked)}",
        "Data questions with no tool call": f"{sum('no_tool' in r['check_failed'] for r in checked)}",
        "Latency p50": f"{percentile(lat, 0.5):.2f} s",
        "Latency p95": f"{percentile(lat, 0.95):.2f} s",
        "Latency max": f"{max(lat):.2f} s",
        "Over the time budget": f"{sum(r['elapsed_s'] > BUDGET_S for r in rows)}",
        "Truncated (> 182 chars)": f"{sum(r['truncated'] for r in rows)}",
        "Errors": f"{sum(bool(r['error']) for r in rows)}",
        "Model calls per screen": f"{statistics.mean(r['model_requests'] for r in rows):.2f}",
        "Input tokens per screen": f"{avg_in:.0f}",
        "Output tokens per screen": f"{avg_out:.0f}",
        "Cost per 1,000 screens": f"${(avg_in * PRICE_IN + avg_out * PRICE_OUT) / 1000:.2f}",
    }


def table(title: str, left: str, right: str, before: dict, after: dict) -> str:
    lines = [f"### {title}", "", f"| Metric | {left} | {right} |", "| --- | --- | --- |"]
    lines += [f"| {key} | {before[key]} | {after[key]} |" for key in before]
    return "\n".join(lines) + "\n"


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("Usage: python compare.py runs/v1-....csv runs/v2-....csv")
    v1, v2 = load(sys.argv[1]), load(sys.argv[2])
    out = table("All screens", "V1 (before)", "V2 (after)", metrics(v1), metrics(v2))

    if "route" in v2[0]:
        v2_agent = [r for r in v2 if r["route"] == "agent"]
        questions = {r["question"] for r in v2_agent}
        v1_same = [r for r in v1 if r["question"] in questions]
        out += "\n" + table(
            "Only the questions V2 still sends to the model (router screens left out of both columns)",
            "V1, same questions", "V2, agent route", metrics(v1_same), metrics(v2_agent),
        )
    print(out)
    path = Path("runs") / f"compare-{Path(sys.argv[1]).stem}-vs-{Path(sys.argv[2]).stem}.md"
    path.write_text(out, encoding="utf-8")
    print(f"Saved: {path}")


if __name__ == "__main__":
    main()