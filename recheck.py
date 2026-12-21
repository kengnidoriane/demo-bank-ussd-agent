"""Re-check an existing batch CSV against what the customer actually SAW on screen.

    python recheck.py runs/v2-20261221-1617.csv

Batch runs before Dec 21 (evening) checked the full answer. When an answer is
longer than 182 characters, USSD only shows the first 179 characters + "...",
so the check must use that visible part. Writes runs/<name>-rechecked.csv.
"""

import csv
import sys
from pathlib import Path

from run_batch import make_evaluator
from scenarios import SCENARIOS
from ussd_core import USSD_MAX_CHARS, ScreenResult


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("Usage: python recheck.py runs/v2-....csv")
    src = Path(sys.argv[1])
    with src.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    checks = [check for scenario in SCENARIOS for _, check in scenario["screens"]]
    questions = [text for scenario in SCENARIOS for text, _ in scenario["screens"]]
    changed = 0
    for i, row in enumerate(rows):
        k = i % len(checks)
        if row["question"] != questions[k]:
            sys.exit(f"Row {i + 2}: question does not match scenarios.py, cannot re-check.")
        answer = row["answer"]
        shown = answer if len(answer) <= USSD_MAX_CHARS else answer[: USSD_MAX_CHARS - 3] + "..."
        screen = ScreenResult(answer=answer, shown=shown, elapsed_s=float(row["elapsed_s"]), chars=len(answer),
                              truncated=len(answer) > USSD_MAX_CHARS, within_budget=row["within_budget"] == "True",
                              tools_used=[t for t in row["tools_used"].split(",") if t])
        result = make_evaluator(checks[k])(screen)
        new = (str(bool(result.get("ussd.checked"))), str(bool(result.get("ussd.correct", False))),
               result.get("ussd.check_failed", ""))
        if (row["checked"], row["correct"], row["check_failed"]) != new:
            changed += 1
            print(f"Changed: {row['session_id']} | {row['question']} | now correct={new[1]} ({new[2]})")
        row["checked"], row["correct"], row["check_failed"] = new
    out = src.with_name(src.stem + "-rechecked.csv")
    with out.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{changed} screen(s) changed. Saved: {out}")


if __name__ == "__main__":
    main()