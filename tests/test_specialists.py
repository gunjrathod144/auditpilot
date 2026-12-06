import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.agents.intake import stop_if_intake_failed  # noqa: E402


def _names(agent) -> list[str]:
    return [t.__name__ for t in agent.tools]


def test_order_and_parallel() -> None:
    assert [a.name for a in root_agent.sub_agents] == ["intake_agent", "specialists", "risk_agent", "skeptic_loop", "report_agent"]
    assert type(root_agent.sub_agents[1]).__name__ == "ParallelAgent"


def test_each_agent_has_only_its_tools() -> None:
    found = {a.name: (_names(a), a.output_key) for a in root_agent.sub_agents[1].sub_agents}
    assert found == {
        "anomaly_agent": (["benford_test", "find_duplicates", "find_split_payments",
                           "find_weekend_round"], "anomaly_findings"),
        "vendor_agent": (["vendor_bank_overlap"], "vendor_findings"),
        "ratio_agent": (["ratio_table"], "ratio_findings"),
        "policy_agent": (["check_approval_limits", "find_split_payments", "retrieve_policy"],
                         "policy_findings"),
    }


def test_specialists_stop_when_intake_failed() -> None:
    for agent in root_agent.sub_agents[1].sub_agents:
        assert agent.before_agent_callback is stop_if_intake_failed
