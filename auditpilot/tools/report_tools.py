"""Build the audit memo. Tables and amounts come from code, never from the model."""
import math
import re
from datetime import datetime, timezone
from typing import Any

from ..schemas import MemoText
from .common import docs_dir, read
from .ledger_tools import check_trial_balance, load_ledger

MEMO_NAME = "audit_memo.md"
NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
CODE = re.compile(r"\b[A-Za-z]{1,4}-?\d+\b")
MONEY = re.compile(r"Rs\s?([\d,]+(?:\.\d+)?)")

LIMITATIONS = [
    "Tests find suspects, not proof. Every finding needs a human conclusion.",
    "Benford's test and ratio trends are screening tools. They do not prove wrongdoing.",
    "Policy matching uses simple keyword retrieval (TF-IDF) over policy.md.",
    "The review covers only the provided ledger, vendor and employee files.",
]


def money(value: float) -> str:
    """Format an amount, e.g. Rs 26,769.02."""
    return f"Rs {value:,.2f}"


def numbers_in(text: str) -> set[float]:
    """Numbers written in a text, ignoring codes such as JE00059, F01 or ACC-5100."""
    cleaned = CODE.sub(" ", text)
    return {float(n.replace(",", "")) for n in NUMBER.findall(cleaned) if n.replace(",", "")}


def _facts() -> dict:
    ledger, trial = load_ledger()["stats"], check_trial_balance()
    return {"rows": ledger["rows"], "total": ledger["total_inr"], "first": ledger["first_date"],
            "last": ledger["last_date"], "gap": trial["stats"]["gap_inr"],
            "no_tie": trial["flagged_ids"], "tb_status": trial["stats"]["status"]}


def unique_total(confirmed: list[dict]) -> float:
    """Total at risk with every ledger entry counted once, even if two findings share it."""
    ids = {e for f in confirmed for e in f["entry_ids"]}
    if not ids:
        return 0.0
    amounts = read("ledger").set_index("entry_id")["amount_inr"]
    return round(float(amounts[[e for e in ids if e in amounts.index]].sum()), 2)


def overlap_note(confirmed: list[dict]) -> str:
    """One line naming findings that share entries, so a reader knows why the total is lower."""
    seen: dict[str, str] = {}
    pairs = []
    for f in confirmed:
        for e in f["entry_ids"]:
            if e in seen and seen[e] != f["id"] and (seen[e], f["id"]) not in pairs:
                pairs.append((seen[e], f["id"]))
            seen.setdefault(e, f["id"])
    if not pairs:
        return ""
    names = ", ".join(f"{a} and {b}" for a, b in pairs)
    return f"Note: {names} share ledger entries. The total counts each entry once."


def allowed_numbers(confirmed: list[dict], appendix: list[dict], facts: dict) -> set[float]:
    """Every number the memo prose may use: values from state and tool outputs only."""
    allowed = {float(facts["rows"]), facts["total"], abs(facts["gap"]), float(len(confirmed)),
               float(len(appendix)), unique_total(confirmed)}
    allowed |= {float(i) for i in range(1, len(confirmed) + 1)}
    allowed |= numbers_in(f"{facts['first']} {facts['last']}")
    for f in confirmed:
        allowed |= {f["amount_at_risk_inr"], float(f["score"]), float(f["likelihood"]),
                    float(f["impact"]), float(len(f["entry_ids"]))}
        allowed |= numbers_in(" ".join([f["title"], f["category"], f["rationale"],
                                        f["status_reason"], *f["evidence"]]))
    for a in appendix:
        allowed |= numbers_in(f"{a['title']} {a['reason']}")
    return allowed


def unverified(text: str, allowed: set[float]) -> list[float]:
    """Numbers in the text that are not in the allowed set."""
    return sorted(n for n in numbers_in(text)
                  if not any(math.isclose(n, a, rel_tol=1e-9, abs_tol=0.005) for a in allowed))


def check_prose(text: Any, confirmed: list[dict], appendix: list[dict],
                facts: dict) -> tuple[str, list[str], list[str]]:
    """Return (summary, actions, warnings). Unverified text is replaced, never trusted."""
    allowed = allowed_numbers(confirmed, appendix, facts)
    warnings: list[str] = []
    try:
        memo = MemoText.model_validate_json(text) if isinstance(text, str) \
            else MemoText.model_validate(text)
    except ValueError:
        memo = None
        warnings.append("The AI-written parts were missing or invalid. A plain summary is used.")
    ids = {f["id"] for f in confirmed}
    summary = memo.executive_summary.strip() if memo else ""
    bad = unverified(summary, allowed) if summary else []
    if not summary or bad:
        if bad:
            warnings.append(f"AI summary rejected: numbers not found in tool outputs: {bad}.")
        summary = fallback_summary(confirmed)
    actions: list[str] = []
    for item in (memo.recommended_actions if memo else []):
        if item.finding_id not in ids:
            warnings.append(f"Action dropped: unknown finding id {item.finding_id}.")
        elif unverified(item.action, allowed):
            warnings.append(f"Action for {item.finding_id} dropped: unverified numbers.")
        else:
            actions.append(f"[{item.finding_id}] {item.action.strip()}")
    return summary, actions, warnings


def fallback_summary(confirmed: list[dict]) -> str:
    """Plain summary built by code."""
    if not confirmed:
        return "No findings were confirmed by the skeptic review."
    top = confirmed[0]
    total = unique_total(confirmed)
    return (f"{len(confirmed)} findings were confirmed, with {money(total)} at risk in total. "
            f"The highest ranked is {top['title']} (score {top['score']}).")


def render_memo(status: str, confirmed: list[dict], appendix: list[dict], summary: str,
                actions: list[str], warnings: list[str], comments: list[str],
                signoff: dict | None, facts: dict) -> str:
    """Write the memo text. Status is DRAFT until a human approves."""
    total = unique_total(confirmed)
    note = overlap_note(confirmed)
    out = [f"# Audit Memo\n\n**Status: {status}**\n",
           "## 1. Scope and data\n",
           f"- Ledger rows: {facts['rows']}; period {facts['first']} to {facts['last']}",
           f"- Ledger total: {money(facts['total'])}",
           f"- Trial balance gap: {money(facts['gap'])} ({facts['tb_status']})"
           + (f"; accounts that do not tie: {', '.join(facts['no_tie'])}" if facts["no_tie"] else ""),
           "\n## 2. Executive summary\n", summary,
           f"\nTotal amount at risk in confirmed findings: {money(total)}."
           + (f" {note}" if note else ""),
           "\n## 3. Ranked findings\n",
           "| Rank | ID | Finding | Score (L x I) | Amount at risk |", "|---|---|---|---|---|"]
    for rank, f in enumerate(confirmed, 1):
        out.append(f"| {rank} | {f['id']} | {f['title']} | {f['score']} "
                   f"({f['likelihood']} x {f['impact']}) | {money(f['amount_at_risk_inr'])} |")
    out.append("\n## 4. Evidence\n")
    for f in confirmed:
        out += [f"**{f['id']} {f['title']}**", f"- Entry IDs: {', '.join(f['entry_ids'])}",
                f"- Evidence: {'; '.join(f['evidence'])}", f"- Why: {f['rationale']}",
                f"- Skeptic: {f['status_reason']}\n"]
    out.append("## 5. Recommended actions\n")
    out += [f"- {a}" for a in actions] or ["- None recorded."]
    out.append("\n## 6. Limitations\n")
    out += [f"- {x}" for x in LIMITATIONS] + [f"- {w}" for w in warnings]
    out.append("\n## 7. Appendix: dropped or unresolved findings\n")
    out += [f"- {a['id']} {a['title']} [{a['status']}]: {a['reason']}"
            + (f" (entry IDs: {', '.join(a['entry_ids'])})" if a["entry_ids"] else "")
            for a in appendix] or ["- None."]
    out.append("\n## 8. Sign-off\n")
    if signoff:
        out.append(f"- Decision: {signoff['decision']} by {signoff['by']} at {signoff['at']}")
    else:
        out.append("- Awaiting partner sign-off. Reply approve, changes: <text> or reject: <reason>.")
    if comments:
        out += ["\n**Reviewer comments**"] + [f"- {c}" for c in comments]
    return "\n".join(out) + "\n"


def build_memo(state: Any, status: str = "DRAFT", signoff: dict | None = None) -> str:
    """Render the memo from saved state and write docs/audit_memo.md."""
    confirmed = list(state.get("confirmed_findings") or [])
    appendix = list(state.get("appendix") or [])
    inputs = state.get("memo_inputs") or {}
    text = render_memo(status, confirmed, appendix, inputs.get("summary", ""),
                       inputs.get("actions", []), inputs.get("warnings", []),
                       inputs.get("comments", []), signoff, _facts())
    folder = docs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MEMO_NAME).write_text(text, encoding="utf-8")
    return str(folder / MEMO_NAME)


def now_text() -> str:
    """Current time, in UTC."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
