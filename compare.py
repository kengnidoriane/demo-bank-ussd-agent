"""Before/after table from two batch runs.

    python compare.py runs/v1-20261221-1513.csv runs/v2-YYYYMMDD-HHMM.csv

Prints a Markdown table (ready for the article) and saves it in runs/.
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


def metrics(rows: list[dict]) -> dict:
    n = len(rows)
    checked = [r for r in rows if r["checked"]]
    lat = [r["elapsed_s"] for r in rows]
    avg_in = statistics.mean(r["input_tokens"] for r in rows)
    avg_out = statistics.mean(r["output_tokens"] for r in rows)
    return {
        "Screens": f"{n}",
        "Within budget (5 s, 182 chars)": f"{100 * sum(r['within_budget'] for r in rows) / n:.0f}%",
        "Correct answers (checked)": f"{100 * sum(r['correct'] for r in checked) / len(checked):.0f}%",
        "Within budget but wrong": f"{sum(r['within_budget'] and not r['correct'] for r in checked)}",
        "Data questions with no tool call": f"{sum('no_tool' in r['check_failed'] for r in checked)}",
        "Latency p50": f"{percentile(lat, 0.5):.2f} s",
        "Latency p95": f"{percentile(lat, 0.95):.2f} s",
        "Latency max": f"{max(lat):.2f} s",
        "Over the time budget": f"{sum(r['elapsed_s'] > BUDGET_S for r in rows)}",
        "Errors": f"{sum(bool(r['error']) for r in rows)}",
        "Model calls per screen": f"{statistics.mean(r['model_requests'] for r in rows):.2f}",
        "Input tokens per screen": f"{avg_in:.0f}",
        "Output tokens per screen": f"{avg_out:.0f}",
        "Cost per 1,000 screens": f"${(avg_in * PRICE_IN + avg_out * PRICE_OUT) / 1000:.2f}",
    }


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("Usage: python compare.py runs/v1-....csv runs/v2-....csv")
    before, after = metrics(load(sys.argv[1])), metrics(load(sys.argv[2]))
    lines = ["| Metric | V1 (before) | V2 (after) |", "| --- | --- | --- |"]
    lines += [f"| {key} | {before[key]} | {after[key]} |" for key in before]
    table = "\n".join(lines) + "\n"
    print(table)
    out = Path("runs") / f"compare-{Path(sys.argv[1]).stem}-vs-{Path(sys.argv[2]).stem}.md"
    out.write_text(table, encoding="utf-8")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
