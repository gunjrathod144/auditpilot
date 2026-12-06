import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from auditpilot import tools  # noqa: E402
from auditpilot.tools.common import read  # noqa: E402

CASES = [
    ("load_ledger", "prompt_injection"),
    ("check_trial_balance", "trial_balance_gap"),
    ("find_duplicates", "duplicate_payment"),
    ("find_split_payments", "split_payment"),
    ("find_weekend_round", "sunday_round_amount"),
    ("check_approval_limits", "self_approved"),
    ("vendor_bank_overlap", "shared_bank_account"),
    ("vendor_bank_overlap", "ghost_vendor"),
]


@pytest.mark.parametrize("name,anomaly", CASES)
def test_recall(name: str, anomaly: str) -> None:
    truth = read("ground_truth")
    wanted = set(truth[truth["anomaly_type"] == anomaly]["entry_id"])
    found = set(getattr(tools, name)()["flagged_ids"])
    assert wanted and len(wanted & found) / len(wanted) >= 0.9


def test_benford() -> None:
    stats = tools.benford_test()["stats"]
    assert sum(stats["observed"].values()) == pytest.approx(1, abs=0.01)


def test_ratio_table() -> None:
    assert len(tools.ratio_table()["stats"]["months"]) == 12


@pytest.mark.parametrize("name", [n for n in tools.__all__ if n not in ("retrieve_policy", "verify_entry_ids")])
def test_shape_and_repeatable(name: str) -> None:
    first = getattr(tools, name)()
    assert set(first) == {"test", "flagged_ids", "stats", "notes"}
    assert first == getattr(tools, name)()
