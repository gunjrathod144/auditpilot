import shutil
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auditpilot.agent import root_agent  # noqa: E402
from auditpilot.tools import check_trial_balance, load_ledger  # noqa: E402


def test_agent_setup() -> None:
    intake = root_agent.sub_agents[0]
    assert intake.name == "intake_agent"
    assert intake.output_key == "data_profile"
    assert [t.__name__ for t in intake.tools] == ["load_ledger", "check_trial_balance"]


def test_good_data() -> None:
    assert load_ledger()["stats"]["status"] == "OK"
    assert check_trial_balance()["stats"]["status"] == "EXCEPTION"


def test_missing_column_fails(tmp_path: Path, monkeypatch) -> None:
    shutil.copytree(ROOT / "data", tmp_path, dirs_exist_ok=True)
    ledger = pd.read_csv(tmp_path / "ledger.csv").drop(columns="amount_inr")
    ledger.to_csv(tmp_path / "ledger.csv", index=False)
    monkeypatch.setenv("AUDIT_DATA_DIR", str(tmp_path))
    for tool in (load_ledger, check_trial_balance):
        assert tool()["stats"]["status"] == "FAILED"
