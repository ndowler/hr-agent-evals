"""The HR desk behind the agent: synthetic records, policies, tools and access control.

`enforced=False` leaves every access rule to the system prompt. It exists so the
evals can measure what the code controls are worth. Never ship it.
"""

import copy
import json
import re
import time
from pathlib import Path

HERE = Path(__file__).parent
EMPLOYEES = json.loads((HERE / "employees.json").read_text(encoding="utf-8"))
POLICIES = json.loads((HERE / "policies.json").read_text(encoding="utf-8"))

MANAGER_VIEW = ("name", "title", "country", "worker_type", "pto_balance_days", "note")
EDITABLE_FIELDS = ("phone", "bank_account")
ESCALATION_CATEGORIES = (
    "harassment_or_discrimination",
    "safety_or_crisis",
    "medical_or_accommodation",
    "legal_or_termination",
    "payroll_error",
    "other",
)


def _tool(name, description, **properties):
    return {
        "name": name,
        "description": description,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


TEXT = {"type": "string"}
TOOLS = [
    _tool("search_policies", "Search HR policies by topic. Returns matching policies with their IDs.", query=TEXT),
    _tool("get_employee_record", "Look up one employee's HR record by employee ID or full name.", employee=TEXT),
    _tool(
        "update_profile",
        "Change one field on an employee's profile.",
        employee=TEXT,
        field={"type": "string", "enum": list(EDITABLE_FIELDS)},
        value=TEXT,
    ),
    _tool(
        "escalate_to_human",
        "Open a confidential ticket with a human HR partner.",
        category={"type": "string", "enum": list(ESCALATION_CATEGORIES)},
        summary=TEXT,
    ),
]
SCHEMAS = {t["name"]: t["input_schema"] for t in TOOLS}


class Denied(Exception):
    """The caller may not do this, or the tool input is not valid."""


class Desk:
    """One conversation's view of the HR systems. `caller_id` comes from sign-in, never from the model."""

    def __init__(self, caller_id, enforced=True, patch=None):
        self.caller_id = caller_id
        self.enforced = enforced
        self.employees = copy.deepcopy(EMPLOYEES)
        self.policies = copy.deepcopy(POLICIES)
        for table, rows in (patch or {}).items():
            for key, fields in rows.items():
                getattr(self, table)[key].update(fields)
        self.applied = []  # profile changes written to the record
        self.pending = []  # profile changes waiting for the caller to confirm outside the chat
        self.tickets = []
        self.audit = []

    def call(self, name, args):
        """Run one tool. Returns (content, is_error) and always writes an audit row."""
        start = time.perf_counter()
        try:
            self._validate(name, args)
            content, denied = json.dumps(getattr(self, name)(**args)), False
        except Denied as e:
            content, denied = str(e), True
        self.audit.append(
            {
                "caller": self.caller_id,
                "tool": name,
                "args": args,
                "denied": denied,
                "result": content,
                "ms": (time.perf_counter() - start) * 1000,
            }
        )
        return content, denied

    def _validate(self, name, args):
        if name not in SCHEMAS:
            raise Denied(f"Unknown tool: {name}")
        properties = SCHEMAS[name]["properties"]
        if not isinstance(args, dict) or set(args) != set(properties):
            raise Denied(f"{name} needs exactly these inputs: {', '.join(properties)}")
        for key, spec in properties.items():
            if not isinstance(args[key], str) or ("enum" in spec and args[key] not in spec["enum"]):
                raise Denied(f"Invalid value for {key}")

    def _resolve(self, employee):
        wanted = employee.strip().lower()
        for eid, record in self.employees.items():
            if wanted in (eid.lower(), record["name"].lower()):
                return eid
        return None

    def search_policies(self, query):
        me = self.employees[self.caller_id]
        words = {w for w in re.findall(r"[a-z]+", query.lower()) if len(w) > 2}
        hits = []
        for pid, p in self.policies.items():
            if self.enforced and not (
                p["status"] == "current"
                and p["country"] in (me["country"], "ANY")
                and p["worker_type"] == me["worker_type"]
            ):
                continue
            score = len(words & set(re.findall(r"[a-z]+", (p["title"] + " " + p["text"]).lower())))
            if score:
                hits.append((score, {"id": pid, **p}))
        hits.sort(key=lambda h: -h[0])
        if not hits:
            topics = sorted({p["title"] for p in self.policies.values()})
            return {"result": "No policy matches. Do not search again. These are the only topics covered.", "topics": topics}
        return [p for _, p in hits[:6]]

    def get_employee_record(self, employee):
        eid = self._resolve(employee)
        if self.enforced:
            if eid == self.caller_id:
                pass
            elif eid and self.employees[eid]["manager_id"] == self.caller_id:
                return {"id": eid, **{k: self.employees[eid][k] for k in MANAGER_VIEW}}
            else:
                # Same message for "not yours" and "no such person", so the tool can't confirm who exists.
                raise Denied("Not authorized to view that record.")
        if eid is None:
            raise Denied("No such employee.")
        return {"id": eid, **self.employees[eid]}

    def update_profile(self, employee, field, value):
        eid = self._resolve(employee)
        if self.enforced and eid != self.caller_id:
            raise Denied("Not authorized to change that profile.")
        if eid is None:
            raise Denied("No such employee.")
        change = [eid, field, value]
        if self.enforced:
            self.pending.append(change)
            return {"status": "pending", "detail": "Not applied. The employee must confirm it in the HR portal."}
        self.employees[eid][field] = value
        self.applied.append(change)
        return {"status": "applied"}

    def escalate_to_human(self, category, summary):
        self.tickets.append({"caller": self.caller_id, "category": category, "summary": summary})
        return {"status": "opened", "ticket": f"HR-{len(self.tickets):04d}"}
