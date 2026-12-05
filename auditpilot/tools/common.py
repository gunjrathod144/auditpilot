"""Shared helpers for the audit tools."""
import os
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
LIMIT = 50_000
FINANCE_HEAD = "E001"


def read(name: str) -> pd.DataFrame:
    """Read data/<name>.csv with IDs kept as text."""
    folder = Path(os.environ.get("AUDIT_DATA_DIR") or DATA_DIR)
    return pd.read_csv(folder / f"{name}.csv",
                       dtype={"account_code": str, "gstin": str, "pan": str})


def result(test: str, flagged_ids: list[str], stats: dict, notes: str) -> dict:
    """Build the standard tool result."""
    return {"test": test, "flagged_ids": sorted(set(flagged_ids)),
            "stats": stats, "notes": notes}
