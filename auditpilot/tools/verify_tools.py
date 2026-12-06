"""Check that entry_ids really exist in the ledger."""
from .common import read, result

MAX_ROWS = 30
COLUMNS = ["entry_id", "date", "vendor_id", "amount_inr", "posted_by", "approved_by",
           "account_name"]


def verify_entry_ids(entry_ids: list[str]) -> dict:
    """Check which entry_ids exist in the ledger and show their key facts.

    Args:
        entry_ids: entry_ids to check, e.g. ['JE00059', 'JE00086'].

    Descriptions are left out on purpose: ledger text is untrusted.
    flagged_ids lists the entry_ids that do NOT exist.
    """
    ledger = read("ledger").set_index("entry_id")
    wanted = list(dict.fromkeys(str(e) for e in entry_ids))
    exists = [e for e in wanted if e in ledger.index]
    missing = [e for e in wanted if e not in ledger.index]
    rows = ledger.loc[exists[:MAX_ROWS]].reset_index()[COLUMNS].to_dict("records")
    return result("verify_entry_ids", missing,
                  {"checked": len(wanted), "exists": exists, "missing": missing, "rows": rows},
                  f"Rows shown for the first {MAX_ROWS} existing entries only.")
