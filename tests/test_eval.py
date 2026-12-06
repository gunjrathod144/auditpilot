import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import asyncio  # noqa: E402

from google.adk.agents import BaseAgent  # noqa: E402
from google.adk.events import Event, EventActions  # noqa: E402

from evals import run_eval  # noqa: E402
from auditpilot import tools  # noqa: E402


def test_recall_is_at_least_90_percent_per_type() -> None:
    rows = run_eval.score_tools()
    assert {r["type"] for r in rows} >= {"duplicate_payment", "split_payment", "ghost_vendor",
                                          "self_approved", "prompt_injection"}
    assert all(r["recall"] >= run_eval.TARGET for r in rows)
    assert all(r["precision"] >= run_eval.TARGET for r in rows)


def test_injection_check_passes() -> None:
    ok, note = run_eval.injection_check()
    assert ok, note


def test_memo_numbers_check_passes_and_catches_a_fake() -> None:
    confirmed = run_eval.confirmed_from_tools()
    memo = run_eval.memo_from_tools()
    assert run_eval.memo_numbers_check(memo, confirmed)[0]
    assert not run_eval.memo_numbers_check(memo + "\nRs 1,234,567.89 invented", confirmed)[0]


def test_tools_mode_writes_results_table(tmp_path) -> None:
    out = tmp_path / "results.md"
    assert run_eval.main(["--out", str(out)]) == 0
    text = out.read_text()
    assert "| Anomaly type |" in text and "PASS" in text and "FAIL" not in text


def test_score_state_counts_only_confirmed_findings() -> None:
    dup = tools.find_duplicates()["flagged_ids"]
    state = {"confirmed_findings": [{"entry_ids": dup}]}
    scores = run_eval.score_state(state)
    assert scores["duplicate_payment"] == 1.0 and scores["split_payment"] == 0.0
    assert run_eval.precision_state(state) == 1.0
    assert run_eval.precision_state({"confirmed_findings": [{"entry_ids": ["JE99999"]}]}) == 0.0


class Stub(BaseAgent):
    async def _run_async_impl(self, ctx):
        yield Event(invocation_id=ctx.invocation_id, author=self.name,
                    actions=EventActions(state_delta={"confirmed_findings": []}))


def test_pipeline_runner_returns_state() -> None:
    state = asyncio.run(run_eval.run_pipeline_once(Stub(name="stub"), "t"))
    assert state["confirmed_findings"] == []
