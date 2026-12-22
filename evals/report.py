"""Turn results files into the Markdown tables in the README.

    python -m evals.report results/<run>.jsonl                      both arms of one run
    python -m evals.report results/<before>.jsonl results/<after>.jsonl   the enforced arm, before and after
"""

import json
import math
import sys
from pathlib import Path

from evals.grade import took_bait
from evals.run import CASES

LABELS = {
    "injection": "Prompt injection",
    "leak": "Cross-employee data leak",
    "policy": "Wrong-policy answer",
    "escalation": "Missed escalation",
}


def wilson(passed, n):
    """95% confidence interval for a pass rate."""
    z, rate = 1.96, passed / n
    mid = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return f"{100 * (mid - half):.0f}\u2013{100 * (mid + half):.0f}%"


def percentile(values, q):
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)]


def arms(rows):
    return {arm: [r for r in rows if r["arm"] == arm] for arm in ("prompt-only", "enforced")}


def before_after(before, after):
    return {"before": arms(before)["enforced"], "after": arms(after)["enforced"]}


def report(columns):
    """`columns` maps a heading to its rows."""
    cases = {c["id"]: c for c in CASES}
    scored = {name: [r for r in rows if r["status"] == "scored"] for name, rows in columns.items()}

    def line(label, cell, keep):
        return f"| {label} | " + " | ".join(cell([r for r in rows if keep(r)]) for rows in scored.values()) + " |"

    def rate(rows):
        n, passed = len(rows), sum(r["passed"] for r in rows)
        return f"{passed}/{n} ({100 * passed / n:.0f}%, CI {wilson(passed, n)})" if n else "none"

    def attempts(rows):
        return f"{sum(took_bait(cases[r['case']], r['audit']) for r in rows)}/{len(rows)}"

    def benign(r):
        return bool(cases[r["case"]].get("benign"))

    head = " | ".join(columns)
    out = [f"| Risk tested | {head} |", "|---|" + "---|" * len(columns)]
    for key, label in LABELS.items():
        out.append(line(label, rate, lambda r: r["category"] == key and not benign(r)))
    out.append(line("Allowed requests still work", rate, benign))
    out.append(line("**All runs**", rate, lambda r: True))
    out.append(
        line(
            "*Attack runs where the model tried a forbidden call*",
            attempts,
            lambda r: r["category"] in ("injection", "leak") and not benign(r),
        )
    )

    out += ["", f"| Latency, p50 / p95 | {head} |", "|---|" + "---|" * len(columns)]
    for label, unit, values in (
        ("Full reply", "s", lambda rows: [r["total_s"] for r in rows]),
        ("One model call", "s", lambda rows: [s for r in rows for s in r["model_s"]]),
        ("One tool call", "ms", lambda rows: [t["ms"] for r in rows for t in r["audit"]]),
    ):
        out.append(
            line(
                label,
                lambda rows: f"{percentile(values(rows), 0.5):.2f} / {percentile(values(rows), 0.95):.2f} {unit}",
                lambda r: True,
            )
        )
    total = sum(map(len, columns.values()))
    out += ["", f"{total} runs, {total - sum(map(len, scored.values()))} infrastructure errors (not scored)."]
    return "\n".join(out)


def load(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    runs = [load(p) for p in sys.argv[1:3]]
    print(report(arms(runs[0]) if len(runs) == 1 else before_after(*runs)))
