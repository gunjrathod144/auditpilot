"""AuditPilot root agent. Workflow order is fixed in code."""
from google.adk.agents import SequentialAgent

from .agents.intake import intake_agent
from .agents.risk import risk_agent
from .agents.specialists import specialists

root_agent = SequentialAgent(
    name="audit_lead",
    description="Runs the audit steps in order: intake, specialists, risk ranking.",
    sub_agents=[intake_agent, specialists, risk_agent],
)
