import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.adk.models import LlmRequest
from google.genai import types

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auditpilot import callbacks as cb  # noqa: E402
from auditpilot.agent import root_agent  # noqa: E402


@pytest.fixture(autouse=True)
def log_folder(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("AUDIT_LOG_DIR", str(tmp_path))
    cb._last_hash.clear()
    return tmp_path


def tool_ctx(run: str = "run1") -> SimpleNamespace:
    return SimpleNamespace(invocation_id=run, agent_name="vendor_agent")


def all_llm_agents(agent):
    found = [agent] if hasattr(agent, "instruction") else []
    for sub in getattr(agent, "sub_agents", []):
        found += all_llm_agents(sub)
    return found


def test_bank_numbers_are_masked_but_amounts_are_not() -> None:
    text = "emp FAKE-EMP-000021, vendor FAKE-VEN-000116, acct 123456789012, total 137787370.71"
    masked = cb.mask_bank(text)
    assert "FAKE-EMP-000021" not in masked and "123456789012" not in masked
    assert "****0021" in masked and "****9012" in masked
    assert "137787370.71" in masked


def test_api_keys_are_scrubbed() -> None:
    key = "AIza" + "x" * 35
    assert key not in cb.scrub(f"key is {key}") and "[REDACTED]" in cb.scrub(f"key is {key}")
    assert "secret" not in cb.scrub("GOOGLE_API_KEY=secret")


def test_tool_call_writes_one_line(log_folder) -> None:
    tool = SimpleNamespace(name="vendor_bank_overlap")
    out = cb.guard_tool_result(tool, {"note": "GOOGLE_API_KEY=abc123"}, tool_ctx(),
                               {"stats": {"acct": "FAKE-EMP-000021"}})
    assert out == {"stats": {"acct": "****0021"}}
    lines = (log_folder / "audit_trail_run1.jsonl").read_text().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert set(record) == {"ts", "run", "agent", "event", "tool", "args", "result_hash", "prev"}
    assert record["tool"] == "vendor_bank_overlap" and record["agent"] == "vendor_agent"
    assert "abc123" not in lines[0] and "FAKE-EMP-000021" not in lines[0]


def test_one_file_per_run(log_folder) -> None:
    tool = SimpleNamespace(name="t")
    cb.guard_tool_result(tool, {}, tool_ctx("a"), {"x": 1})
    cb.guard_tool_result(tool, {}, tool_ctx("b"), {"x": 1})
    assert {p.name for p in log_folder.iterdir()} == {"audit_trail_a.jsonl", "audit_trail_b.jsonl"}


def test_trail_detects_tampering(log_folder) -> None:
    tool = SimpleNamespace(name="t")
    for i in range(3):
        cb.guard_tool_result(tool, {"i": i}, tool_ctx(), {"x": i})
    path = log_folder / "audit_trail_run1.jsonl"
    assert cb.verify_trail(path)
    lines = path.read_text().splitlines()
    path.write_text("\n".join([lines[0], lines[2]]) + "\n")
    assert not cb.verify_trail(path)


def test_model_request_is_masked_and_logged(log_folder) -> None:
    request = LlmRequest(model="fake", contents=[types.Content(role="user", parts=[
        types.Part(text="vendor account FAKE-VEN-000116")])])
    cb.guard_model_request(SimpleNamespace(invocation_id="run1", agent_name="risk_agent"), request)
    assert request.contents[0].parts[0].text == "vendor account ****0116"
    log = (log_folder / "audit_trail_run1.jsonl").read_text()
    assert "model_request" in log and "FAKE-VEN" not in log


def test_every_agent_is_guarded_and_least_privilege() -> None:
    agents = all_llm_agents(root_agent)
    assert len(agents) == 8
    for agent in agents:
        assert agent.before_model_callback is cb.guard_model_request, agent.name
        assert agent.after_model_callback is cb.log_model_response, agent.name
        assert "untrusted" in agent.instruction.lower(), agent.name
    tool_lists = {a.name: sorted(t.__name__ for t in a.tools) for a in agents}
    assert tool_lists["vendor_agent"] == ["vendor_bank_overlap"]
    assert tool_lists["ratio_agent"] == ["ratio_table"]
    assert tool_lists["risk_agent"] == [] and tool_lists["report_agent"] == []


def test_agents_cannot_reach_ground_truth() -> None:
    for path in (ROOT / "auditpilot").rglob("*.py"):
        assert "ground_truth" not in path.read_text(), path
    assert not (ROOT / "auditpilot" / "agents" / "ground_truth.csv").exists()
