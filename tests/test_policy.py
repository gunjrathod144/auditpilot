import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.tools import find_split_payments, retrieve_policy  # noqa: E402
from auditpilot.tools.common import read  # noqa: E402

QUESTIONS = [
    ("who approves a payment above Rs 50,000", "4.2"),
    ("same person posted and approved the payment", "1.1"),
    ("payment broken into smaller parts to avoid the limit", "4.3"),
    ("vendor has no GSTIN or PAN", "5.1"),
    ("vendor bank account same as an employee account", "5.2"),
]


@pytest.mark.parametrize("question,clause", QUESTIONS)
def test_right_clause_is_top1(question: str, clause: str) -> None:
    hits = retrieve_policy(question)["stats"]["clauses"]
    assert hits[0]["clause_id"] == clause
    assert hits[0]["quote"]


def test_nonsense_returns_nothing() -> None:
    assert retrieve_policy("zzzz qqqq")["stats"]["clauses"] == []


def test_policy_agent_wired() -> None:
    agents = {a.name: a for a in root_agent.sub_agents[1].sub_agents}
    policy = agents["policy_agent"]
    assert policy.output_key == "policy_findings"
    assert [t.__name__ for t in policy.tools] == [
        "check_approval_limits", "find_split_payments", "retrieve_policy"]


def test_breaches_available_to_agent() -> None:
    from auditpilot.tools import check_approval_limits
    truth = read("ground_truth")
    got = set(check_approval_limits()["flagged_ids"]) | set(find_split_payments()["flagged_ids"])
    want = set(truth[truth["anomaly_type"].isin(["self_approved", "split_payment"])]["entry_id"])
    assert want <= got
