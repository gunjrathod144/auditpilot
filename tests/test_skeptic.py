import asyncio
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from google.adk.models import BaseLlm, LlmResponse  # noqa: E402
from google.adk.runners import InMemoryRunner  # noqa: E402
from google.genai import types  # noqa: E402

from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.agents.skeptic import (drop_missing, review_finding, skeptic_agent,  # noqa: E402
                                       skeptic_loop)


def finding(id_: str, ids: list[str], status: str = "open") -> dict:
    return {"id": id_, "category": "x", "title": f"title {id_}", "entry_ids": ids,
            "evidence": ["tool 1"], "amount_at_risk_inr": 1.0, "likelihood": 3, "impact": 3,
            "rationale": "r", "status": status, "status_reason": "", "score": 9}


REAL_A, REAL_B = ["JE00059", "JE00086"], ["JE01529"]
FAKE = ["JE99999"]


def test_fake_entry_id_is_dropped_with_reason() -> None:
    out = {f["id"]: f for f in drop_missing([finding("REAL", REAL_A), finding("FAKE", FAKE)])}
    assert out["REAL"]["status"] == "open"
    assert out["FAKE"]["status"] == "dropped"
    assert "JE99999" in out["FAKE"]["status_reason"]


def test_code_overrides_a_lenient_review() -> None:
    findings = [finding("FAKE", FAKE)]
    updated, outcome = review_finding(findings, "FAKE", "confirmed", "looks fine")
    assert outcome["ok"] and updated[0]["status"] == "dropped"


def test_bad_reviews_are_refused() -> None:
    findings = [finding("A", REAL_A)]
    assert not review_finding(findings, "A", "maybe", "x")[1]["ok"]
    assert not review_finding(findings, "A", "confirmed", "   ")[1]["ok"]
    assert not review_finding(findings, "ZZ", "confirmed", "x")[1]["ok"]


def test_wiring() -> None:
    assert root_agent.sub_agents[-1] is skeptic_loop
    assert skeptic_loop.max_iterations == 3
    assert [t.__name__ for t in skeptic_agent.tools] == ["verify_entry_ids", "record_review"]


class FakeSkeptic(BaseLlm):
    """Stands in for Gemini. Turn 1: record a verdict for every finding. Turn 2: say done."""

    model: str = "fake"
    verdict: str = "confirmed"
    rounds: list = []

    async def generate_content_async(self, llm_request, stream=False):
        last = llm_request.contents[-1]
        if any(p.function_response for p in (last.parts or [])):
            self.rounds.append("done")
            yield LlmResponse(content=types.Content(role="model", parts=[types.Part(text="ok")]))
            return
        calls = [types.Part(function_call=types.FunctionCall(
            name="record_review",
            args={"finding_id": fid, "status": self.verdict, "reason": "fake review"}))
            for fid in ("A", "B", "FAKE")]
        yield LlmResponse(content=types.Content(role="model", parts=calls))


def run_loop(verdict: str):
    fake = FakeSkeptic(verdict=verdict, rounds=[])
    agent = skeptic_agent.model_copy(update={"model": fake})
    loop = skeptic_loop.model_copy(update={"sub_agents": [agent, skeptic_loop.sub_agents[1]]})

    async def go():
        runner = InMemoryRunner(agent=loop, app_name="t")
        state = {"ranked_findings": [finding("A", REAL_A), finding("B", REAL_B),
                                     finding("FAKE", FAKE)],
                 "rejected_findings": [], "status_load_ledger": "OK",
                 "status_check_trial_balance": "OK"}
        session = await runner.session_service.create_session(
            app_name="t", user_id="u", state=state)
        async for _ in runner.run_async(
                user_id="u", session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part(text="go")])):
            pass
        done = await runner.session_service.get_session(
            app_name="t", user_id="u", session_id=session.id)
        return done.state, fake.rounds

    return asyncio.run(go())


def test_loop_confirms_real_drops_fake_and_stops_early() -> None:
    state, rounds = run_loop("confirmed")
    assert [f["id"] for f in state["confirmed_findings"]] == ["A", "B"]
    assert [a["id"] for a in state["appendix"]] == ["FAKE"]
    assert "JE99999" in state["appendix"][0]["reason"]
    assert len(rounds) == 1


def test_loop_stops_after_three_rounds_and_keeps_unresolved() -> None:
    state, rounds = run_loop("needs_evidence")
    assert len(rounds) == 3
    assert state["confirmed_findings"] == []
    assert {a["id"]: a["status"] for a in state["appendix"]} == {
        "A": "needs_evidence", "B": "needs_evidence", "FAKE": "dropped"}
