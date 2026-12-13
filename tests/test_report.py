import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.agents import BaseAgent, SequentialAgent
from google.adk.events import Event, EventActions
from google.adk.runners import InMemoryRunner
from google.genai import types

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auditpilot import tools  # noqa: E402
from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.agents.report import report_agent, write_draft  # noqa: E402
from auditpilot.agents.signoff import parse_signoff, signoff_gate  # noqa: E402
from auditpilot.agents.skeptic import review_finding  # noqa: E402
from auditpilot.tools.report_tools import MONEY, check_prose, _facts  # noqa: E402
from auditpilot.tools.risk_tools import build_ranked_findings  # noqa: E402


def assessment(id_: str, title: str, ids: list[str], likelihood: int, impact: int) -> dict:
    return {"id": id_, "category": "x", "title": title, "entry_ids": ids,
            "evidence": ["find_duplicates tool"], "likelihood": likelihood, "impact": impact,
            "rationale": "exact matches"}


@pytest.fixture()
def state(tmp_path, monkeypatch) -> dict:
    """A finished audit: real tool outputs, confirmed by the skeptic, one dropped fake."""
    monkeypatch.setenv("AUDIT_DOCS_DIR", str(tmp_path))
    raw = {"findings": [
        assessment("F01", "Duplicate payments", tools.find_duplicates()["flagged_ids"], 4, 3),
        assessment("F02", "Split payments", tools.find_split_payments()["flagged_ids"], 5, 4),
        assessment("F03", "Made up", ["JE99999"], 5, 5)]}
    ranked, rejected = build_ranked_findings(raw)
    known = set(tools.verify_entry_ids([e for f in ranked for e in f["entry_ids"]])["stats"]["exists"])
    for f in ranked:
        ranked, _ = review_finding(ranked, f["id"], "confirmed", "evidence supports it", known)
    return {"ranked_findings": ranked, "rejected_findings": rejected,
            "confirmed_findings": [f for f in ranked if f["status"] == "confirmed"],
            "appendix": [{"id": f["id"], "title": f["title"], "entry_ids": f["entry_ids"],
                          "status": f["status"], "reason": f["status_reason"]}
                         for f in ranked if f["status"] != "confirmed"],
            "status_load_ledger": "OK", "status_check_trial_balance": "EXCEPTION"}


def ctx(state: dict, text: str = "") -> SimpleNamespace:
    return SimpleNamespace(state=state, user_content=types.Content(
        role="user", parts=[types.Part(text=text)]))


def memo_text(tmp_path: Path) -> str:
    return (tmp_path / "audit_memo.md").read_text(encoding="utf-8")


def test_full_flow_draft_then_final(state, tmp_path) -> None:
    write_draft(ctx(state))
    assert state["memo_status"] == "DRAFT" and "**Status: DRAFT**" in memo_text(tmp_path)
    reply = signoff_gate(ctx(state, "approve Gunj"))
    assert state["memo_status"] == "FINAL"
    assert "**Status: FINAL**" in memo_text(tmp_path) and "by Gunj" in memo_text(tmp_path)
    assert "FINAL" in reply.parts[0].text


def test_no_final_without_approval(state, tmp_path) -> None:
    write_draft(ctx(state))
    reply = signoff_gate(ctx(state, "looks good to me"))
    assert state["memo_status"] == "DRAFT" and "**Status: DRAFT**" in memo_text(tmp_path)
    assert "waiting for sign-off" in reply.parts[0].text


def test_changes_and_reject(state, tmp_path) -> None:
    write_draft(ctx(state))
    signoff_gate(ctx(state, "changes: add vendor names"))
    assert state["memo_status"] == "DRAFT" and "add vendor names" in memo_text(tmp_path)
    signoff_gate(ctx(state, "reject: not enough evidence"))
    assert state["memo_status"] == "REJECTED" and "REJECTED" in memo_text(tmp_path)


def test_restart_runs_pipeline_again(state) -> None:
    write_draft(ctx(state))
    assert signoff_gate(ctx(state, "start audit")) is None
    assert state["memo_status"] is None


def test_parse_signoff() -> None:
    assert parse_signoff("Approve") == ("approve", "")
    assert parse_signoff("changes: fix x") == ("changes", "fix x")
    assert parse_signoff("reject - bad") == ("reject", "bad")
    assert parse_signoff("approval pending") is None


def test_every_amount_in_memo_comes_from_tool_outputs(state, tmp_path) -> None:
    write_draft(ctx(state))
    facts = _facts()
    allowed = {facts["total"], abs(facts["gap"])}
    confirmed = state["confirmed_findings"]
    for f in confirmed:
        rows = tools.verify_entry_ids(f["entry_ids"])["stats"]["rows"]
        allowed.add(round(sum(r["amount_inr"] for r in rows), 2))
    allowed.add(round(sum(a for a in allowed - {facts["total"], abs(facts["gap"])}), 2))
    amounts = [float(m.replace(",", "")) for m in MONEY.findall(memo_text(tmp_path))]
    assert amounts
    for amount in amounts:
        assert any(abs(amount - a) < 0.01 for a in allowed), amount


def test_dropped_appendix_with_reason(state, tmp_path) -> None:
    write_draft(ctx(state))
    text = memo_text(tmp_path)
    assert "## 7. Appendix" in text and "F03" in text and "not in ledger" in text
    assert "JE99999" in text.split("## 7. Appendix")[1]
    assert "F03" not in text.split("## 3. Ranked findings")[1].split("## 4. Evidence")[0]


def test_invented_numbers_in_ai_text_are_rejected(state) -> None:
    confirmed, appendix = state["confirmed_findings"], state["appendix"]
    bad = {"executive_summary": "We found Rs 9,99,99,999.00 missing.", "recommended_actions": [
        {"finding_id": "F01", "action": "Stop duplicate payments."},
        {"finding_id": "F99", "action": "Invented finding."}]}
    summary, actions, warnings = check_prose(bad, confirmed, appendix, _facts())
    assert "99999999" not in summary.replace(",", "") and "confirmed" in summary
    assert actions == ["[F01] Stop duplicate payments."]
    assert any("rejected" in w for w in warnings) and any("F99" in w for w in warnings)


def test_real_numbers_in_ai_text_are_kept(state) -> None:
    top = state["confirmed_findings"][0]
    good = {"executive_summary": f"{top['title']} puts Rs {top['amount_at_risk_inr']:,.2f} at risk.",
            "recommended_actions": []}
    summary, _, warnings = check_prose(good, state["confirmed_findings"], state["appendix"], _facts())
    assert summary == good["executive_summary"] and not warnings


def test_missing_ai_text_falls_back(state) -> None:
    summary, _, warnings = check_prose(None, state["confirmed_findings"], state["appendix"], _facts())
    assert summary and warnings


def test_agent_wired() -> None:
    assert root_agent.sub_agents[-1] is report_agent
    assert report_agent.output_schema.__name__ == "MemoText" and not report_agent.tools
    assert root_agent.before_agent_callback is signoff_gate


class Probe(BaseAgent):
    async def _run_async_impl(self, ctx):
        yield Event(invocation_id=ctx.invocation_id, author=self.name,
                    actions=EventActions(state_delta={"pipeline_ran": True}))


def test_gate_stops_pipeline_from_rerunning(state, tmp_path) -> None:
    write_draft(ctx(state))
    root = SequentialAgent(name="g", sub_agents=[Probe(name="probe")],
                           before_agent_callback=signoff_gate)

    async def go(text: str) -> dict:
        runner = InMemoryRunner(agent=root, app_name="t")
        session = await runner.session_service.create_session(
            app_name="t", user_id="u", state={k: state[k] for k in (
                "confirmed_findings", "appendix", "memo_status", "memo_inputs")})
        async for _ in runner.run_async(user_id="u", session_id=session.id,
                                        new_message=types.Content(role="user",
                                                                  parts=[types.Part(text=text)])):
            pass
        return (await runner.session_service.get_session(
            app_name="t", user_id="u", session_id=session.id)).state

    done = asyncio.run(go("approve"))
    assert done["memo_status"] == "FINAL" and not done.get("pipeline_ran")


def test_total_counts_shared_entries_once() -> None:
    from auditpilot.tools.common import read
    from auditpilot.tools.report_tools import overlap_note, unique_total
    ledger = read("ledger")
    a, b = ledger["entry_id"].iloc[0], ledger["entry_id"].iloc[1]
    amount = {r.entry_id: r.amount_inr for r in ledger.itertuples()}
    first = {"id": "F04", "entry_ids": [a, b], "amount_at_risk_inr": amount[a] + amount[b]}
    second = {"id": "F05", "entry_ids": [a, b], "amount_at_risk_inr": amount[a] + amount[b]}
    assert unique_total([first, second]) == round(amount[a] + amount[b], 2)
    assert "F04 and F05" in overlap_note([first, second])
    assert overlap_note([first]) == ""
