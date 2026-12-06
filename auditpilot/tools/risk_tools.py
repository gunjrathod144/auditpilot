"""Code that turns the model's ratings into scored, ranked findings."""
from typing import Any

from ..schemas import Assessment, Finding, RiskAssessment
from .common import read


def build_ranked_findings(raw: Any) -> list[dict]:
    """Validate the agent output, add amounts from the ledger, add scores, sort by score.

    Unknown entry_ids are dropped. A finding left with no valid entry_id is dropped.
    """
    assessment = RiskAssessment.model_validate_json(raw) if isinstance(raw, str) \
        else RiskAssessment.model_validate(raw)
    amounts = read("ledger").set_index("entry_id")["amount_inr"]
    finished: list[Finding] = []
    for item in assessment.findings:
        ids = [e for e in dict.fromkeys(item.entry_ids) if e in amounts.index]
        if not ids:
            continue
        data = item.model_dump(exclude={"entry_ids"})
        finished.append(Finding(**data, entry_ids=ids,
                                amount_at_risk_inr=round(float(amounts[ids].sum()), 2)))
    finished.sort(key=lambda f: (-f.score, -f.amount_at_risk_inr, f.id))
    return [f.model_dump() for f in finished]


__all__ = ["build_ranked_findings", "Assessment"]
