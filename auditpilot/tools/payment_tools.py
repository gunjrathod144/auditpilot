"""Tests that look for suspicious payments."""
import pandas as pd

from .common import FINANCE_HEAD, LIMIT, read, result


def find_duplicates() -> dict:
    """Find payments with the same vendor and exactly the same amount."""
    df = read("ledger")
    dup = df[df.duplicated(["vendor_id", "amount_inr"], keep=False)]
    groups = dup.groupby(["vendor_id", "amount_inr"]).ngroups
    return result("find_duplicates", dup["entry_id"].tolist(), {"groups": int(groups)},
                  "Both the original and the repeat are listed.")


def find_split_payments() -> dict:
    """Find 3 or more same-day payments to one vendor, each just under Rs 50,000."""
    df = read("ledger")
    near = df[df["amount_inr"].between(0.9 * LIMIT, LIMIT, inclusive="left")]
    size = near.groupby(["vendor_id", "date"])["entry_id"].transform("size")
    hit = near[size >= 3]
    groups = hit.groupby(["vendor_id", "date"]).ngroups
    return result("find_split_payments", hit["entry_id"].tolist(), {"groups": int(groups)},
                  "Possible splitting to avoid the approval limit (policy 4.3).")


def find_weekend_round() -> dict:
    """Find Sunday payments with amounts that are multiples of Rs 1,000."""
    df = read("ledger")
    sunday = pd.to_datetime(df["date"]).dt.day_name() == "Sunday"
    hit = df[sunday & (df["amount_inr"] % 1000 == 0)]
    return result("find_weekend_round", hit["entry_id"].tolist(), {"count": len(hit)},
                  "Needs written justification (policy 7.1).")


def check_approval_limits() -> dict:
    """Find self-approved payments and large payments not approved by the finance head."""
    df = read("ledger")
    own = df["posted_by"] == df["approved_by"]
    over = (df["amount_inr"] > LIMIT) & (df["approved_by"] != FINANCE_HEAD)
    return result("check_approval_limits", df[own | over]["entry_id"].tolist(),
                  {"self_approved": int(own.sum()), "over_limit_wrong_approver": int(over.sum())},
                  "Policy clauses 1.1 and 4.2.")


def vendor_bank_overlap() -> dict:
    """Find vendors sharing a bank account with an employee, and vendors missing GSTIN or PAN."""
    vendors, staff, ledger = read("vendors"), read("employees"), read("ledger")
    shared = vendors[vendors["bank_account"].isin(staff["bank_account"])]["vendor_id"]
    ghost = vendors[vendors["gstin"].isna() | vendors["pan"].isna()]["vendor_id"]
    hit = ledger[ledger["vendor_id"].isin(set(shared) | set(ghost))]
    return result("vendor_bank_overlap", hit["entry_id"].tolist(),
                  {"shared_bank_vendors": sorted(shared), "missing_id_vendors": sorted(ghost)},
                  "Policy clauses 5.1 and 5.2.")
