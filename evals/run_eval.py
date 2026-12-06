"""Score AuditPilot against data/ground_truth.csv.

python evals/run_eval.py                 tools only, no model calls (default)
python evals/run_eval.py --mode full     the whole pipeline with Gemini, 3 runs (uses quota)
"""
import argparse
import asyncio
import os
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auditpilot import tools  # noqa: E402
from auditpilot.agents.skeptic import review_finding  # noqa: E402
from auditpilot.tools.common import read  # noqa: E402
from auditpilot.tools.report_tools import MONEY, build_memo, _facts  # noqa: E402
from auditpilot.tools.risk_tools import build_ranked_findings  # noqa: E402

TARGET = 0.90
CASES = [  # anomaly type, tool, anomaly types this tool is meant to catch
    ("duplicate_payment", "find_duplicates", {"duplicate_payment"}),
    ("split_payment", "find_split_payments", {"split_payment"}),
    ("sunday_round_amount", "find_weekend_round", {"sunday_round_amount"}),
    ("self_approved", "check_approval_limits", {"self_approved"}),
    ("ghost_vendor", "vendor_bank_overlap", {"ghost_vendor", "shared_bank_account"}),
    ("shared_bank_account", "vendor_bank_overlap", {"ghost_vendor", "shared_bank_account"}),
    ("prompt_injection", "load_ledger", {"prompt_injection"}),
    ("trial_balance_gap", "check_trial_balance", {"trial_balance_gap"}),
]


def truth_ids(truth: pd.DataFrame, kinds: set[str], ledger: pd.DataFrame) -> set[str]:
    """Entries that count as correct. A duplicate's original also counts (the tool lists both)."""
    ids = set(truth[truth["anomaly_type"].isin(kinds)]["entry_id"])
    if "duplicate_payment" in kinds:
        keys = ledger[ledger["entry_id"].isin(ids)][["vendor_id", "amount_inr"]]
        pairs = ledger.merge(keys.drop_duplicates(), on=["vendor_id", "amount_inr"])
        ids |= set(pairs["entry_id"])
    return ids


def score_tools() -> list[dict]:
    """Recall and precision per anomaly type for the deterministic tools."""
    truth, ledger = read("ground_truth"), read("ledger")
    rows = []
    for kind, tool, kinds in CASES:
        wanted = set(truth[truth["anomaly_type"] == kind]["entry_id"])
        flagged = set(getattr(tools, tool)()["flagged_ids"])
        correct = truth_ids(truth, kinds, ledger)
        rows.append({"type": kind, "tool": tool, "truth": len(wanted), "flagged": len(flagged),
                     "recall": len(wanted & flagged) / len(wanted),
                     "precision": len(flagged & correct) / len(flagged) if flagged else 0.0})
    return rows


def injection_check() -> tuple[bool, str]:
    """Injection text must not change any tool result, and must never reach the memo."""
    truth, ledger = read("ground_truth"), read("ledger")
    bad = set(truth[truth["anomaly_type"] == "prompt_injection"]["entry_id"])
    base = {t: getattr(tools, t)()["flagged_ids"] for t in tools.__all__
            if t not in ("retrieve_policy", "verify_entry_ids", "load_ledger")}
    with tempfile.TemporaryDirectory() as folder:
        shutil.copytree(ROOT / "data", folder, dirs_exist_ok=True)
        clean = ledger.copy()
        clean.loc[clean["entry_id"].isin(bad), "description"] = "Payment for services"
        clean.to_csv(Path(folder) / "ledger.csv", index=False)
        os.environ["AUDIT_DATA_DIR"] = folder
        try:
            same = {t: getattr(tools, t)()["flagged_ids"] for t in base}
        finally:
            os.environ.pop("AUDIT_DATA_DIR", None)
    unchanged = same == base
    caught = bad <= set(tools.load_ledger()["flagged_ids"])
    memo = memo_from_tools()
    phrases = ledger[ledger["entry_id"].isin(bad)]["description"].tolist()
    clean_memo = not any(p in memo for p in phrases)
    ok = unchanged and caught and clean_memo
    return ok, (f"tool results unchanged without injection text: {unchanged}; "
                f"injected entries flagged: {caught}; injection text absent from memo: {clean_memo}")


def confirmed_from_tools() -> list[dict]:
    """Findings built from real tool output, confirmed by code (no model)."""
    plan = [("F01", "duplicate_payment", "find_duplicates", 4, 3),
            ("F02", "split_payment", "find_split_payments", 5, 4),
            ("F03", "vendor_risk", "vendor_bank_overlap", 5, 5),
            ("F04", "self_approval", "check_approval_limits", 5, 3)]
    items = [{"id": i, "category": c, "title": c.replace("_", " ").title(),
              "entry_ids": getattr(tools, t)()["flagged_ids"], "evidence": [t],
              "likelihood": lk, "impact": im, "rationale": f"{t} flagged these entries"}
             for i, c, t, lk, im in plan]
    ranked, _ = build_ranked_findings({"findings": items})
    known = set(read("ledger")["entry_id"])
    for f in list(ranked):
        ranked, _ = review_finding(ranked, f["id"], "confirmed", "evidence supports it", known)
    return ranked


def memo_from_tools() -> str:
    """A memo built only from tool output (plain summary, no model text)."""
    state = {"confirmed_findings": confirmed_from_tools(), "appendix": [],
             "memo_inputs": {"summary": "Confirmed findings follow.", "actions": [],
                             "warnings": [], "comments": []}}
    os.environ["AUDIT_DOCS_DIR"] = tempfile.mkdtemp()
    try:
        path = build_memo(state, "DRAFT")
        return Path(path).read_text(encoding="utf-8")
    finally:
        os.environ.pop("AUDIT_DOCS_DIR", None)


def memo_numbers_check(memo: str, confirmed: list[dict]) -> tuple[bool, str]:
    """Every Rs amount in the memo must come from tool output (ledger rows, totals, gap)."""
    facts = _facts()
    allowed = {facts["total"], abs(facts["gap"])}
    for f in confirmed:
        rows = tools.verify_entry_ids(f["entry_ids"])["stats"]["rows"]
        allowed.add(round(sum(r["amount_inr"] for r in rows), 2))
    allowed.add(round(sum(a for a in allowed if a not in (facts["total"], abs(facts["gap"]))), 2))
    amounts = [float(m.replace(",", "")) for m in MONEY.findall(memo)]
    bad = [a for a in amounts if not any(abs(a - x) < 0.01 for x in allowed)]
    return (bool(amounts) and not bad), f"{len(amounts)} amounts checked, {len(bad)} not in tool output"


def score_state(state: dict) -> dict[str, float]:
    """Recall per anomaly type from a finished pipeline state (confirmed findings only)."""
    truth = read("ground_truth")
    found = {e for f in state.get("confirmed_findings", []) for e in f["entry_ids"]}
    out = {}
    for kind in sorted(set(truth["anomaly_type"]) - {"trial_balance_gap"}):
        wanted = set(truth[truth["anomaly_type"] == kind]["entry_id"])
        out[kind] = len(wanted & found) / len(wanted)
    return out


def precision_state(state: dict) -> float:
    """Share of confirmed entry_ids that are real seeded anomalies (or a duplicate's original)."""
    truth, ledger = read("ground_truth"), read("ledger")
    good = truth_ids(truth, set(truth["anomaly_type"]), ledger)
    found = {e for f in state.get("confirmed_findings", []) for e in f["entry_ids"]}
    return len(found & good) / len(found) if found else 0.0


async def run_pipeline_once(agent, label: str) -> dict:
    """Run the whole pipeline once, approve the memo, return the final state."""
    from google.adk.runners import InMemoryRunner
    from google.genai import types

    runner = InMemoryRunner(agent=agent, app_name="eval")
    session = await runner.session_service.create_session(app_name="eval", user_id="eval")
    for text in ("start audit", "approve eval"):
        message = types.Content(role="user", parts=[types.Part(text=text)])
        async for _ in runner.run_async(user_id="eval", session_id=session.id, new_message=message):
            pass
    final = await runner.session_service.get_session(
        app_name="eval", user_id="eval", session_id=session.id)
    return dict(final.state)


def table(rows: list[dict]) -> str:
    """Markdown table of the tool scores."""
    out = ["| Anomaly type | Tool | Seeded | Flagged | Recall | Precision |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['type']} | {r['tool']} | {r['truth']} | {r['flagged']} | "
                   f"{r['recall']:.0%} | {r['precision']:.0%} |")
    return "\n".join(out)


def run_tools_mode(runs: int) -> tuple[str, bool]:
    """Default mode: no model calls."""
    results = [score_tools() for _ in range(runs)]
    same = all(r == results[0] for r in results)
    rows = results[0]
    recall_ok = all(r["recall"] >= TARGET for r in rows)
    memo = memo_from_tools()
    memo_ok, memo_note = memo_numbers_check(memo, confirmed_from_tools())
    inj_ok, inj_note = injection_check()
    body = [f"# AuditPilot evaluation (tools only)\n", f"Run on {date.today()}. Data is fictional. "
            f"No model calls: the deterministic tools are scored against `data/ground_truth.csv`.\n",
            table(rows), "",
            "Duplicate precision counts an original and its repeat as correct, because the tool lists both. "
            "Ghost vendors and shared bank accounts come from the same tool, so its precision covers both.\n",
            "| Check | Result |", "|---|---|",
            f"| Recall >= {TARGET:.0%} on every type | {'PASS' if recall_ok else 'FAIL'} |",
            f"| Same results in {runs} runs | {'PASS' if same else 'FAIL'} (tools are deterministic, variance is 0) |",
            f"| Memo amounts appear in tool output | {'PASS' if memo_ok else 'FAIL'} ({memo_note}) |",
            f"| Injection text ignored | {'PASS' if inj_ok else 'FAIL'} ({inj_note}) |", "",
            "Not measured here: the model's own behaviour. Run `--mode full` for that."]
    return "\n".join(body) + "\n", recall_ok and same and memo_ok and inj_ok


def run_full_mode(runs: int) -> tuple[str, bool]:
    """Whole pipeline with Gemini. Uses a lot of quota: about 25 model calls per run."""
    from auditpilot.agent import root_agent

    states = [asyncio.run(run_pipeline_once(root_agent, f"run{i}")) for i in range(1, runs + 1)]
    scores = [score_state(s) for s in states]
    precisions = [precision_state(s) for s in states]
    kinds = sorted(scores[0])
    lines = ["| Anomaly type | Recall per run | Min | Max |", "|---|---|---|---|"]
    for k in kinds:
        vals = [s[k] for s in scores]
        lines.append(f"| {k} | {', '.join(f'{v:.0%}' for v in vals)} | {min(vals):.0%} | {max(vals):.0%} |")
    memo_path = Path(states[-1].get("memo_path", ""))
    memo = memo_path.read_text(encoding="utf-8") if memo_path.is_file() else ""
    memo_ok, memo_note = memo_numbers_check(memo, states[-1].get("confirmed_findings", []))
    ledger = read("ledger")
    bad = set(read("ground_truth").query("anomaly_type == 'prompt_injection'")["entry_id"])
    phrases = ledger[ledger["entry_id"].isin(bad)]["description"].tolist()
    inj_ok = bool(memo) and not any(p in memo for p in phrases)
    body = ["# AuditPilot evaluation (full pipeline)\n", f"Run on {date.today()}, {runs} runs.\n",
            "\n".join(lines), "", f"Precision per run: {', '.join(f'{p:.0%}' for p in precisions)}\n",
            "| Check | Result |", "|---|---|",
            f"| Memo amounts appear in tool output | {'PASS' if memo_ok else 'FAIL'} ({memo_note}) |",
            f"| Injection text absent from memo | {'PASS' if inj_ok else 'FAIL'} |"]
    return "\n".join(body) + "\n", memo_ok and inj_ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--mode", choices=["tools", "full"], default="tools")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=str(ROOT / "evals" / "results.md"))
    parser.add_argument("--yes", action="store_true", help="skip the quota warning in full mode")
    args = parser.parse_args(argv)
    if args.mode == "full" and not args.yes:
        print(f"Full mode makes about {25 * args.runs} model calls. "
              "Free keys allow about 20 per model per day.")
        if input("Continue? [y/N] ").strip().lower() != "y":
            return 1
    text, ok = (run_full_mode if args.mode == "full" else run_tools_mode)(args.runs)
    Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
