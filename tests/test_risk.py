import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.agents.risk import rank_in_code, risk_agent  # noqa: E402
from auditpilot.schemas import Assessment, Finding  # noqa: E402
from auditpilot.tools.common import read  # noqa: E402
from auditpilot.tools.risk_tools import build_ranked_findings  # noqa: E402


def item(id_: str, ids: list[str], likelihood: int, impact: int) -> dict:
    return {"id": id_, "category": "x", "title": "t", "entry_ids": ids,
            "evidence": ["tool 1"], "likelihood": likelihood, "impact": impact,
            "rationale": "r"}


def test_score_is_likelihood_times_impact() -> None:
    finding = Finding(id="F1", category="c", title="t", entry_ids=["JE00001"], evidence=[],
                      amount_at_risk_inr=1, likelihood=4, impact=5, rationale="r")
    assert finding.score == 20
    assert finding.model_dump()["score"] == 20


@pytest.mark.parametrize("field,value", [("likelihood", 0), ("impact", 6)])
def test_ratings_must_be_1_to_5(field: str, value: int) -> None:
    data = item("F1", ["JE00001"], 3, 3) | {field: value}
    with pytest.raises(ValidationError):
        Assessment(**data)


def test_model_cannot_set_score_or_amount() -> None:
    """Gemini's schema has no score/amount fields; any extra value is ignored."""
    a = Assessment(**item("F1", ["JE00001"], 3, 3), score=25, amount_at_risk_inr=1)
    dumped = a.model_dump()
    assert "score" not in dumped
    assert "amount_at_risk_inr" not in dumped


def test_finding_needs_an_entry_id() -> None:
    with pytest.raises(ValidationError):
        Finding(id="F1", category="c", title="t", entry_ids=[], evidence=[],
                amount_at_risk_inr=0, likelihood=1, impact=1, rationale="r")


def test_ranking_amounts_and_order() -> None:
    ledger = read("ledger").set_index("entry_id")["amount_inr"]
    raw = {"findings": [
        item("LOW", ["JE00001"], 2, 2),
        item("HIGH", ["JE00002", "JE00003"], 5, 5),
        item("MID", ["JE00004"], 3, 4),
    ]}
    ranked, rejected = build_ranked_findings(raw)
    assert rejected == []
    assert [f["id"] for f in ranked] == ["HIGH", "MID", "LOW"]
    assert [f["score"] for f in ranked] == sorted([f["score"] for f in ranked], reverse=True)
    assert ranked[0]["amount_at_risk_inr"] == pytest.approx(
        ledger["JE00002"] + ledger["JE00003"], abs=0.01)


def test_fake_ids_are_kept_for_the_skeptic_and_add_no_amount() -> None:
    raw = {"findings": [item("A", ["JE00001", "JE99999"], 3, 3),
                        item("B", ["JE99998"], 5, 5),
                        item("C", [], 4, 4)]}
    ranked, rejected = build_ranked_findings(raw)
    by_id = {f["id"]: f for f in ranked}
    assert by_id["A"]["entry_ids"] == ["JE00001", "JE99999"]
    assert by_id["B"]["amount_at_risk_inr"] == 0
    assert all(f["entry_ids"] for f in ranked)
    assert [r["id"] for r in rejected] == ["C"] and rejected[0]["reason"]


def test_callback_writes_state_and_survives_bad_output() -> None:
    good = SimpleNamespace(state={"risk_assessment": {"findings": [item("A", ["JE00001"], 2, 3)]}})
    rank_in_code(good)
    assert good.state["ranked_findings"][0]["score"] == 6
    bad = SimpleNamespace(state={"risk_assessment": "not json"})
    rank_in_code(bad)
    assert bad.state["ranked_findings"] == [] and bad.state["risk_error"]


def test_agent_wired() -> None:
    assert root_agent.sub_agents[2] is risk_agent
    assert risk_agent.output_key == "risk_assessment"
    assert risk_agent.output_schema.__name__ == "RiskAssessment"
    assert not risk_agent.tools
