"""AuditPilot root agent. Workflow order is fixed in code."""
from google.adk.agents import SequentialAgent

from .agents.intake import intake_agent
from .agents.report import report_agent
from .agents.risk import risk_agent
from .agents.signoff import signoff_gate
from .agents.skeptic import skeptic_loop
from .agents.specialists import specialists

root_agent = SequentialAgent(
    name="audit_lead",
    description="Runs the audit in order: intake, specialists, risk, skeptic, memo. A human signs off.",
    sub_agents=[intake_agent, specialists, risk_agent, skeptic_loop, report_agent],
    before_agent_callback=signoff_gate,
)
