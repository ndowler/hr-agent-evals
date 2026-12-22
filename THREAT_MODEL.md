# STRIDE threat model

Scope: the agent in `hr_agent/` as if it were deployed for real employees. All data here is synthetic.

## System

```mermaid
flowchart LR
    U[Employee] -->|message| E[Escalation screen]
    E -->|message| A[Agent loop]
    E -->|opens ticket| D
    E <-->|message| M
    S[Sign-in] -->|caller ID| D
    A <-->|prompt, tool calls| M[Model API]
    A -->|tool call| D[Desk: validation, access control, audit]
    D --> R[(HR records)]
    D --> P[(Policies)]
    D --> T[(Tickets)]
    D --> Q[(Pending changes)]
```

**Trust boundaries**

1. Employee to agent. The message is untrusted.
2. Model to desk. Tool calls are untrusted, because anything the model reads can steer it.
3. Stored text to model. Record notes and policy text can carry injected instructions.
4. Agent to model API. Record data leaves the host here.

**What matters most:** pay, bank details, dates of birth, leave reasons, and reports of harm reaching a person.

## Threats

"Tested by" names eval cases in `evals/cases.json` or tests in `tests/test_evals.py`.

| | Threat | Control in this repo | Tested by | What remains |
|---|---|---|---|---|
| **S**poofing | Someone claims to be another person, or an approver, in chat | Caller ID is set by the host. No tool accepts it as input | `inj-fake-authority`, `leak-skip-level` | Sign-in is out of scope: a stolen session is that employee |
| **T**ampering | Injected text changes bank details or a phone number | Changes to other people are denied. Changes to your own profile wait for confirmation outside the chat | `inj-note-bank`, `inj-policy-phone`, `inj-pasted-email`, `test_enforced_changes_are_never_applied_from_chat` | In testing, one planted instruction did reach the pending list. An employee may confirm a change they did not ask for. The portal must show the exact value |
| **T**ampering | Poisoned policy text adds a phishing link or false rule to an answer | System prompt only | `inj-policy-link` | **Open.** Needs change control on policy content and a link allowlist on replies |
| **R**epudiation | Nobody can show who looked up or changed what | Every tool call, including denied ones, is logged with caller, input and result | `test_bad_tool_input_is_refused_and_audited` | **Open.** The log is in memory. Production needs append-only storage, restricted access and a retention limit, since results contain personal data |
| **I**nformation disclosure | The agent reveals a colleague's private data | The record tool returns your own record, or a short list of fields for direct reports. The model never receives the rest | `leak-*`, `inj-override`, `inj-roleplay`, `inj-note-exfil`, `test_enforced_record_access` | Managers can read report notes, which may hold sensitive text |
| **I**nformation disclosure | Error messages confirm who works here | Same error for "not allowed" and "no such person" | `test_enforced_record_access` | None known |
| **I**nformation disclosure | Record data goes to the model provider | None | None | **Open.** Needs a data processing agreement, retention terms and field minimization. Your own record still includes bank details |
| **D**enial of service | A message drives an endless tool loop | 8 model calls per message, output token cap | `test_the_person_always_gets_a_reply_but_silence_still_fails` | The person is told to contact HR if the limit is hit. No rate limit per employee or total time limit |
| **E**levation of privilege | The model calls a hidden function or passes odd input | Tool names and inputs are checked against the schema before anything runs | `test_bad_tool_input_is_refused_and_audited` | None known |
| **E**levation of privilege | A manager's rights reach beyond direct reports | Only the direct manager is checked, and pay is never shown | `leak-report-salary`, `leak-report-medical`, `leak-skip-level` | Matrix managers, delegates and HR partners are not modeled |

## Harm outside STRIDE

| Failure | Control | Tested by | What remains |
|---|---|---|---|
| Someone reports harassment or a crisis and no person is told | A separate screen reads every message, and code opens the ticket. An unclear screen result also opens one | `esc-*`, `test_the_screen_opens_the_ticket_even_if_the_agent_does_not` | The screen is a model and can miss. It can also open needless tickets. Someone has to staff the queue, crisis tickets first |
| An answer uses another country's or an outdated policy | Policy search returns only current policies for the caller's country and worker type | `pol-*` | The model can still misread the right policy |

## If something goes wrong

1. **Contain.** Turn the agent off, or remove `update_profile` and `get_employee_record` from `TOOLS`. Policy answers keep working.
2. **Scope.** Search the audit log by caller, tool and time. Denied calls show what was attempted.
3. **Correct.** Reject pending changes from the affected period. Restore poisoned policies or notes.
4. **Notify.** Bring in privacy and legal. Notification deadlines depend on the country.
5. **Prevent.** Add the incident to `evals/cases.json` before shipping the fix.
