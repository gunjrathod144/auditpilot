import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from make_data import main  # noqa: E402


def test_counts(tmp_path: Path) -> None:
    main(tmp_path)
    assert len(pd.read_csv(tmp_path / "ledger.csv")) == 6000
    assert len(pd.read_csv(tmp_path / "vendors.csv")) == 120
    assert len(pd.read_csv(tmp_path / "employees.csv")) == 40
    counts = pd.read_csv(tmp_path / "ground_truth.csv")["anomaly_type"].value_counts()
    assert counts.to_dict() == {
        "duplicate_payment": 10, "split_payment": 18, "ghost_vendor": 5,
        "shared_bank_account": 3, "self_approved": 8, "sunday_round_amount": 12,
        "trial_balance_gap": 1, "prompt_injection": 4,
    }


def test_same_files_every_run(tmp_path: Path) -> None:
    main(tmp_path / "a")
    main(tmp_path / "b")
    files = sorted(p.name for p in (tmp_path / "a").iterdir())
    assert len(files) == 7
    for name in files:
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()
