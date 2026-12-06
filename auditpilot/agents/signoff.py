"""Human sign-off gate. Only a human message can turn a DRAFT memo into FINAL."""
import re

from google.adk.agents.callback_context import CallbackContext
from google.genai import types

from ..tools.report_tools import build_memo, now_text

COMMAND = re.compile(r"^\s*(approve[d]?|request changes|changes|reject(?:ed)?)\b[\s:,-]*(.*)$",
                     re.IGNORECASE | re.DOTALL)
RESTART = re.compile(r"\b(start|restart|rerun|run)\b.*\baudit\b", re.IGNORECASE)
HELP = ("The memo is waiting for sign-off. Reply 'approve', 'changes: <what to change>' "
        "or 'reject: <reason>'. Say 'start audit' to run the audit again.")


def parse_signoff(text: str) -> tuple[str, str] | None:
    """Return (decision, note) for a sign-off message, or None."""
    match = COMMAND.match(text or "")
    if not match:
        return None
    word = match.group(1).lower()
    decision = ("approve" if word.startswith("approve")
                else "reject" if word.startswith("reject") else "changes")
    return decision, match.group(2).strip()


def _say(text: str) -> types.Content:
    return types.Content(role="model", parts=[types.Part(text=text)])


def signoff_gate(callback_context: CallbackContext) -> types.Content | None:
    """Runs before the whole pipeline. Handles sign-off in code, never by the model."""
    state = callback_context.state
    parts = callback_context.user_content.parts if callback_context.user_content else []
    text = " ".join(p.text for p in parts if p.text)
    status = state.get("memo_status")
    if status not in ("DRAFT", "FINAL", "REJECTED"):
        return None
    if RESTART.search(text):
        state["memo_status"] = None
        return None
    if status in ("FINAL", "REJECTED"):
        return _say(f"This memo is already {status}. Say 'start audit' to run the audit again.")
    command = parse_signoff(text)
    if command is None:
        return _say(HELP)
    decision, note = command
    inputs = dict(state.get("memo_inputs") or {})
    if decision == "approve":
        signoff = {"decision": "approved", "by": note or "reviewer", "at": now_text()}
        state["memo_status"] = "FINAL"
        state["memo_path"] = build_memo(state, "FINAL", signoff)
        return _say("Approved. The memo is now FINAL (docs/audit_memo.md).")
    if decision == "reject":
        signoff = {"decision": "rejected", "by": note or "no reason given", "at": now_text()}
        state["memo_status"] = "REJECTED"
        state["memo_path"] = build_memo(state, "REJECTED", signoff)
        return _say("Rejected. The memo is marked REJECTED and is not final.")
    inputs["comments"] = list(inputs.get("comments", [])) + [note or "(no details given)"]
    state["memo_inputs"] = inputs
    state["memo_path"] = build_memo(state, "DRAFT")
    return _say("Changes recorded in the memo. It stays DRAFT. Re-run the audit to regenerate, "
                "or reply 'approve' / 'reject: <reason>'.")
