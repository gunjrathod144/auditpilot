"""Pydantic shapes for findings. The model fills Assessment; code builds Finding."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field


class Assessment(BaseModel):
    """What the risk agent is allowed to write. No score, no amount: code adds those."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="Short unique id, e.g. F01")
    category: str = Field(description="e.g. duplicate_payment, split_payment, vendor_risk, policy_breach")
    title: str = Field(description="One-line title")
    entry_ids: list[str] = Field(description="entry_ids copied from the specialist findings")
    evidence: list[str] = Field(description="Tool names and numbers that support it")
    likelihood: int = Field(ge=1, le=5, description="1 unlikely .. 5 almost certain")
    impact: int = Field(ge=1, le=5, description="Use the rubric in the instruction")
    rationale: str = Field(description="Short reason for the two ratings")


class RiskAssessment(BaseModel):
    """The risk agent's whole output."""

    model_config = ConfigDict(extra="forbid")

    findings: list[Assessment]


class Finding(BaseModel):
    """A finished finding. score and amount_at_risk_inr come from code."""

    id: str
    category: str
    title: str
    entry_ids: list[str] = Field(min_length=1)
    evidence: list[str]
    amount_at_risk_inr: float = Field(ge=0)
    likelihood: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
    rationale: str
    status: Literal["open", "confirmed", "needs_evidence", "dropped"] = "open"
    status_reason: str = ""

    @computed_field  # type: ignore[prop-decorator]
    @property
    def score(self) -> int:
        """Likelihood x impact."""
        return self.likelihood * self.impact


class Action(BaseModel):
    """One recommended action, tied to a finding."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(description="id of a confirmed finding")
    action: str = Field(description="What management should do. No new numbers.")


class MemoText(BaseModel):
    """The only parts of the memo the model writes. Tables and amounts come from code."""

    model_config = ConfigDict(extra="forbid")

    executive_summary: str = Field(description="3-5 sentences. Use only numbers found in the findings.")
    recommended_actions: list[Action]
