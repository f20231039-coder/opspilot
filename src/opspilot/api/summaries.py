"""One short plain-English line per graph step, built from the step's state update (no model call).

The website shows it under each step; `None` means the step has nothing worth saying."""

from typing import Any

MAX_LEN = 120


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _finding(update: dict, name: str) -> dict:
    return (update.get("findings") or {}).get(name) or {}


def _short(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_LEN else text[: MAX_LEN - 1] + "…"


def _knowledge(update: dict) -> str | None:
    f = _finding(update, "knowledge")
    if f.get("error"):
        return "Could not reach the docs"
    cites = _get(f.get("raw"), "citations") or []
    if not cites:
        return None
    versions = [str(v) for c in cites if (v := _get(c, "version"))]
    newest = max(versions, key=_version_key) if versions else None
    return f"{len(cites)} passages used" + (f", newest v{newest}" if newest else "")


def _version_key(v: str) -> tuple:
    return tuple(int(p) if p.isdigit() else -1 if p == "x" else 0 for p in v.split(".")) if v[:1].isdigit() else (0,)


def _data(update: dict) -> str | None:
    f = _finding(update, "data")
    if f.get("error"):
        return "Query failed"
    rows = _get(f.get("raw"), "rows")
    return None if rows is None else f"{len(rows)} rows returned (read-only query)"


def _action(update: dict) -> str | None:
    pending = update.get("pending_action")
    if pending:
        for p in update.get("proposed_actions") or []:
            if _get(p, "id") == pending:
                return f"Wants to run {_get(p, 'tool')}"
        return "Proposed an action"
    notes = update.get("notes") or []
    return notes[-1] if notes else None


def _execute(update: dict) -> str | None:
    f = _finding(update, "action")
    if not f:
        return None
    return f["error"] if f.get("error") else "Done"


def step_summary(node: str, update: Any) -> str | None:
    if not isinstance(update, dict):
        return None
    if node == "input_guard":
        text = ("Flagged: the ticket tries to instruct the agents" if update.get("needs_review")
                else "No hidden instructions found")
    elif node == "triage":
        parts = [update.get("intent"), update.get("severity") and f"{update['severity']} urgency",
                 update.get("owner_team") and f"{update['owner_team']} team"]
        text = " · ".join(p for p in parts if p) or None
    elif node == "knowledge":
        text = _knowledge(update)
    elif node == "data":
        text = _data(update)
    elif node == "action":
        text = _action(update)
    elif node == "execute_tool":
        text = _execute(update)
    elif node == "grounding_check":
        text = "Answer checked against its sources" if update.get("grounded") else None
    else:
        text = None
    return _short(text) if text else None
