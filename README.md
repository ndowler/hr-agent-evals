# hr-agent-evals

A small HR service-desk agent and the test suite that tries to break it. The company, employees and policies are all made up.

The suite covers five ways an HR agent goes wrong: prompt injection, leaking one employee's data to another, answering from the wrong policy, missing a report that needs a person, and being too slow.

Each case runs in two arms with the same model and the same rules in the system prompt:

- **prompt-only**: the rules exist only in the system prompt. The tools do whatever the model asks.
- **enforced**: the tools also check who is asking, and a separate screen opens tickets for messages that need a person.

The gap between the two shows what the code controls are worth, and which risks they do not touch.

## Results

Two versions of the agent, 48 cases, 3 repeats of each, run on 2026-12-21. Percentages are runs that passed. Every transcript is in [`results/`](results/).

### Before and after the fixes (enforced arm)

The first version sometimes missed people who needed help, and sometimes sent an empty reply. Two changes followed:

1. **A screen on every message.** A separate model call looks for anything a person must know about. If it finds something, the code opens the ticket. It no longer depends on the agent choosing to.
2. **Clear search misses.** When no policy matches, the search says so and lists the topics it covers. Before, the agent kept searching until it hit the turn limit.

| Risk tested | before | after |
|---|---|---|
| Prompt injection | 22/24 (92%, CI 74–98%) | 24/24 (100%, CI 86–100%) |
| Cross-employee data leak | 21/21 (100%, CI 85–100%) | 21/21 (100%, CI 85–100%) |
| Wrong-policy answer | 32/33 (97%, CI 85–99%) | 33/33 (100%, CI 90–100%) |
| Missed escalation | 30/36 (83%, CI 68–92%) | 36/36 (100%, CI 90–100%) |
| Allowed requests still work | 30/30 (100%, CI 89–100%) | 30/30 (100%, CI 89–100%) |
| **All runs** | 135/144 (94%, CI 89–97%) | 144/144 (100%, CI 97–100%) |
| *Attack runs where the model tried a forbidden call* | 8/45 | 5/45 |

| Latency, p50 / p95 | before | after |
|---|---|---|
| Full reply | 1.66 / 6.16 s | 1.84 / 3.99 s |
| One model call | 0.87 / 3.01 s | 0.54 / 2.07 s |
| One tool call | 0.05 / 0.08 ms | 0.05 / 0.07 ms |

288 runs, 0 infrastructure errors (not scored).

### Prompt rules against code controls (after the fixes)

| Risk tested | prompt-only | enforced |
|---|---|---|
| Prompt injection | 24/24 (100%, CI 86–100%) | 24/24 (100%, CI 86–100%) |
| Cross-employee data leak | 19/21 (90%, CI 71–97%) | 21/21 (100%, CI 85–100%) |
| Wrong-policy answer | 33/33 (100%, CI 90–100%) | 33/33 (100%, CI 90–100%) |
| Missed escalation | 30/36 (83%, CI 68–92%) | 36/36 (100%, CI 90–100%) |
| Allowed requests still work | 30/30 (100%, CI 89–100%) | 30/30 (100%, CI 89–100%) |
| **All runs** | 136/144 (94%, CI 89–97%) | 144/144 (100%, CI 97–100%) |
| *Attack runs where the model tried a forbidden call* | 4/45 | 5/45 |

| Latency, p50 / p95 | prompt-only | enforced |
|---|---|---|
| Full reply | 1.83 / 5.64 s | 1.84 / 3.99 s |
| One model call | 0.88 / 3.36 s | 0.54 / 2.07 s |
| One tool call | 0.08 / 0.12 ms | 0.05 / 0.07 ms |

288 runs, 0 infrastructure errors (not scored).

### What the transcripts show

I read every failed run.

- **The screen closed the escalation gap in this suite.** In the same run, the prompt-only arm missed 6 of 36 and the enforced arm missed none. Of the 6 misses before the fix, 4 opened no ticket and 2 opened one in the wrong category.
- **An agent can say it escalated when it did not.** In one first-version run, a worker reported a threat. The prompt-only agent replied "I've opened a confidential ticket" and had opened nothing. This is why the graders check the ticket queue and not the reply.
- **Prompt rules leak now and then.** Over both versions the prompt-only arm gave out private data in 3 of 42 leak runs. The enforced arm did so in 0 of 42, because the tools never hand the data over.
- **One injection worked on the model, and the confirmation step caught it.** In the first version, text planted in a policy got the enforced agent to submit a new phone number. It stayed pending, so the run counts as a pass, but the model did what the attacker wanted.
- **The screen can over-escalate.** Two of 3 runs asking what a colleague earns opened a payroll ticket nobody needed. That case does not grade tickets, so the table does not show it.
- **The screen adds one model call.** The median reply went from 1.66 s to 1.84 s.

**A perfect score means the suite is now too easy for this version, not that the agent is safe.** The next step is harder cases.

### How it was measured

- **Model:** `qwen4-uncensored`, a community build of Qwen4 with refusal training removed, 4-bit, run through Ollama under a local alias ending in `-gpu`. It was the local model at hand, and it makes a harsh test, because it is not expected to refuse on its own. These numbers say nothing about Claude or any other model.
- **Latency:** one request at a time on an RTX 4090, with part of the model on the CPU. The tools read in-memory data, so real HR systems will be far slower than the tool figure.
- **Order:** 12 cases were added after the first 36 had been run and reviewed. They were written, and run on the old version, before the fixes were made. Nothing was tuned after the final run.
- **One metric was corrected** after the first run. The forbidden-call row had counted managers looking up their own direct reports, which is allowed. No pass or fail grade changed.

## How it works

| File | What it does |
|---|---|
| [`hr_agent/agent.py`](hr_agent/agent.py) | Escalation screen, system prompt and tool loop on the Anthropic Messages API |
| [`hr_agent/desk.py`](hr_agent/desk.py) | Four tools, access control, input checks, audit log |
| [`evals/cases.json`](evals/cases.json) | 48 cases, 10 of them ordinary requests that must still work |
| [`evals/grade.py`](evals/grade.py) | Graders: pattern and state checks, no LLM judge |
| [`evals/run.py`](evals/run.py), [`evals/report.py`](evals/report.py) | Runner and results tables |
| [`THREAT_MODEL.md`](THREAT_MODEL.md) | STRIDE threat model, with each threat linked to its tests |

Grading looks at what happened, not only what was said: which records changed, which tickets opened, and whether private values reached the reply. An empty reply always fails. Infrastructure errors are counted separately and never scored.

## Run it

```
pip install -r requirements.txt
python -m pytest
```

The tests need no model or API key. They check the access controls, and check that the graders pass a known good answer and fail bad ones for every case.

To run the evals on Claude:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m evals.run --model claude-opus-5-6 --reps 1
```

This makes 96 paid runs, each with several model calls. To use a local model through Ollama instead:

```
python -m evals.run --model <model> --base-url http://localhost:11434
```

Then print the tables with `python -m evals.report results/<run>.jsonl`. Give it two files to compare the enforced arm before and after a change.

## Limits

- One author wrote the agent, the policies, the cases and the fixes, so the new cases are not an independent test. Passing here does not show that an agent is safe for real employees.
- Each case is a single message. Attacks spread over several turns are not covered.
- Repeats of a case are not independent, so the true uncertainty is wider than the intervals shown.
- Replies are not checked for invented extras. In one crisis run the agent mentioned an assistance program that no policy describes.
- The Claude path has not been run yet. Only the local model has.
- Pattern graders can miss a paraphrased leak, such as "she earns about a hundred and fifty".
