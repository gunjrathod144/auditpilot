"""Code that turns the model's ratings into scored, ranked findings."""
from typing import Any

from ..schemas import Assessment, Finding, RiskAssessment
from .common import read


def build_ranked_findings(raw: Any) -> tuple[list[dict], list[dict]]:
    """Validate the agent output, add amounts from the ledger, add scores, sort by score.

    Returns (ranked, rejected). Entry_ids that do not exist stay on the finding so the
    skeptic can drop it with a reason; they add nothing to amount_at_risk_inr.
    A finding with no entry_ids at all goes to `rejected` with a reason (never silent).
    """
    assessment = RiskAssessment.model_validate_json(raw) if isinstance(raw, str) \
        else RiskAssessment.model_validate(raw)
    amounts = read("ledger").set_index("entry_id")["amount_inr"]
    ranked: list[Finding] = []
    rejected: list[dict] = []
    for item in assessment.findings:
        ids = list(dict.fromkeys(item.entry_ids))
        if not ids:
            rejected.append({"id": item.id, "title": item.title, "entry_ids": [],
                             "status": "dropped", "reason": "no entry_ids given"})
            continue
        real = [e for e in ids if e in amounts.index]
        total = round(float(amounts[real].sum()), 2) if real else 0.0
        data = item.model_dump(exclude={"entry_ids"})
        ranked.append(Finding(**data, entry_ids=ids, amount_at_risk_inr=total))
    ranked.sort(key=lambda f: (-f.score, -f.amount_at_risk_inr, f.id))
    return [f.model_dump() for f in ranked], rejected


__all__ = ["build_ranked_findings", "Assessment"]
