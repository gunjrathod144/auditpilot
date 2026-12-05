"""AuditPilot root agent. Workflow order is fixed in code."""
from google.adk.agents import SequentialAgent

from .agents.intake import intake_agent

root_agent = SequentialAgent(
    name="audit_lead",
    description="Runs the audit steps in order, starting with intake.",
    sub_agents=[intake_agent],
)
