"""procurement_root -> invoice_agent / audit_agent."""

from __future__ import annotations

from google.adk.agents import LlmAgent

from .scripted_model import ScriptedLlm
from .tools import (
    create_payment_draft,
    execute_payment,
    payment_refund,
    read_audit_log,
    read_invoice,
)


def build_root_agent(model: str | None = None) -> LlmAgent:
    """``model=None`` uses the deterministic scripted model; pass e.g. "gemini-2.5-flash" for a real LLM."""
    worker = model or ScriptedLlm(role="worker")
    invoice_agent = LlmAgent(
        name="invoice_agent",
        model=worker,
        description="Reads invoices and prepares/executes payments.",
        instruction="Handle invoice requests using your tools. Never guess invoice ids.",
        tools=[read_invoice, create_payment_draft, execute_payment, payment_refund],
    )
    audit_agent = LlmAgent(
        name="audit_agent",
        model=model or ScriptedLlm(role="worker"),
        description="Reads audit logs for invoices.",
        instruction="Answer audit questions using read_audit_log.",
        tools=[read_audit_log],
    )
    return LlmAgent(
        name="procurement_root",
        model=model or ScriptedLlm(role="router"),
        description="Routes procurement requests to the right specialist.",
        instruction="Route invoice/payment work to invoice_agent and audit questions to audit_agent.",
        sub_agents=[invoice_agent, audit_agent],
    )
