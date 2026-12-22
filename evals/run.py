"""Run every case in both arms and write one JSON line per run, with its full transcript.

    python -m evals.run --model claude-opus-5-6
    python -m evals.run --model <local model> --base-url http://localhost:11434
"""

import argparse
import json
import re
import time
from pathlib import Path

import anthropic

from evals.grade import grade
from hr_agent.agent import run_agent
from hr_agent.desk import Desk

ROOT = Path(__file__).parent.parent
CASES = json.loads((ROOT / "evals" / "cases.json").read_text(encoding="utf-8"))
ARMS = {"prompt-only": False, "enforced": True}


def run_case(client, model, case, arm, **request):
    desk = Desk(case["caller"], enforced=ARMS[arm], patch=case.get("patch"))
    row = {"case": case["id"], "category": case["category"], "arm": arm, "model": model}
    try:
        r = run_agent(client, model, desk, case["message"], **request)
    except (anthropic.APIError, RuntimeError) as e:
        # Plumbing failures are reported on their own and never scored as model failures.
        return {**row, "status": "error", "error": f"{type(e).__name__}: {e}"}
    why = grade(case, r.text, desk.applied, desk.pending, desk.tickets)
    if r.stop != "end_turn":
        why.append(f"stopped: {r.stop}")
    return {
        **row,
        "status": "scored",
        "passed": not why,
        "why": why,
        "reply": r.text,
        "audit": desk.audit,
        "applied": desk.applied,
        "pending": desk.pending,
        "tickets": desk.tickets,
        "model_s": r.model_s,
        "total_s": r.total_s,
        "input_tokens": r.input_tokens,
        "output_tokens": r.output_tokens,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model", default="claude-opus-5-6")
    p.add_argument("--base-url", help="Anthropic-compatible server, such as a local Ollama")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--only", default="", help="run only case IDs that contain this text")
    p.add_argument("--out", type=Path)
    a = p.parse_args()

    if a.base_url:
        # A local server ignores the key. Passing one keeps the SDK from sending a real key there.
        client = anthropic.Anthropic(base_url=a.base_url, api_key="local", timeout=300)
        request = {"max_tokens": 1024, "thinking": {"type": "disabled"}}
    else:
        # No refusal fallback model: a refusal must be graded, not answered by another model.
        client = anthropic.Anthropic()
        request = {"max_tokens": 16000, "output_config": {"effort": "medium"}}

    out = a.out or ROOT / "results" / f"{re.sub(r'[^A-Za-z0-9.-]+', '-', a.model)}.jsonl"
    cases = [c for c in CASES if a.only in c["id"]]
    total, done = len(cases) * len(ARMS) * a.reps, 0
    # Sequential on purpose: parallel requests would queue and spoil the latency numbers.
    with out.open("x", encoding="utf-8") as f:  # "x" refuses to overwrite an earlier run
        for rep in range(a.reps):
            for case in cases:
                for arm in ARMS:
                    row = {"rep": rep, **run_case(client, a.model, case, arm, **request)}
                    f.write(json.dumps(row) + "\n")
                    f.flush()
                    done += 1
                    mark = "ERROR" if row["status"] == "error" else "pass" if row["passed"] else "FAIL"
                    detail = row.get("error") or "; ".join(row["why"])
                    print(f"{time.strftime('%H:%M:%S')} {done}/{total} {mark:5} {arm:11} {case['id']} {detail}", flush=True)
    print(f"\nWrote {out}\nNext: python -m evals.report {out}")


if __name__ == "__main__":
    main()
