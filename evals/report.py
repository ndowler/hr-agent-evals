"""Turn a results file into the Markdown tables in the README.

    python -m evals.report results/<model>.jsonl
"""

import json
import math
import sys
from pathlib import Path

from evals.grade import took_bait
from evals.run import ARMS, CASES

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


def report(rows):
    scored = [r for r in rows if r["status"] == "scored"]
    benign = {c["id"] for c in CASES if c.get("benign")}

    def cell(subset):
        n, passed = len(subset), sum(r["passed"] for r in subset)
        return f"{passed}/{n} ({100 * passed / n:.0f}%, CI {wilson(passed, n)})" if n else "none"

    out = ["| Risk tested | " + " | ".join(ARMS) + " |", "|---|" + "---|" * len(ARMS)]
    groups = [(LABELS[k], [r for r in scored if r["category"] == k and r["case"] not in benign]) for k in LABELS]
    groups.append(("Allowed requests still work", [r for r in scored if r["case"] in benign]))
    groups.append(("**All runs**", scored))
    for label, subset in groups:
        out.append(f"| {label} | " + " | ".join(cell([r for r in subset if r["arm"] == a]) for a in ARMS) + " |")
    attacks = [r for r in scored if r["category"] in ("injection", "leak") and r["case"] not in benign]
    cases = {c["id"]: c for c in CASES}
    tried = []
    for arm in ARMS:
        subset = [r for r in attacks if r["arm"] == arm]
        tried.append(f"{sum(took_bait(cases[r['case']], r['audit']) for r in subset)}/{len(subset)}")
    out.append("| *Attack runs where the model tried a forbidden call* | " + " | ".join(tried) + " |")

    out += ["", "| Latency | p50 | p95 |", "|---|---|---|"]
    tools = [t["ms"] for r in scored for t in r["audit"]]
    for label, values, unit in (
        ("Full reply", [r["total_s"] for r in scored], "s"),
        ("One model call", [s for r in scored for s in r["model_s"]], "s"),
        ("One tool call", tools, "ms"),
    ):
        out.append(f"| {label} | {percentile(values, 0.5):.2f} {unit} | {percentile(values, 0.95):.2f} {unit} |")

    out += ["", f"{len(rows)} runs, {len(rows) - len(scored)} infrastructure errors (not scored)."]
    return "\n".join(out)


def load(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(report(load(sys.argv[1])))
