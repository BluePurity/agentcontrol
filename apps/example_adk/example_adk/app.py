"""The instrumented demo app. Integration is the 3 marked lines."""

from __future__ import annotations

from agentcontrol_adk import AgentControlPlugin, Protect  # (1)
from google.adk.apps import App

from .agents import build_root_agent

# Documented local mapping: tool -> stable action name + which arg is the resource.
# (Equivalent settings can be managed in the dashboard's Tools page instead.)
PROTECTED_TOOLS = [
    Protect("read_invoice", action="invoice.read", resource="invoice_id"),
    Protect("create_payment_draft", action="payment.draft", resource="invoice_id"),
    Protect("execute_payment", action="payment.execute", resource="invoice_id"),
    "payment_*",  # protected namespace: unknown payment tools are denied until allowed
]


def build_app(model: str | None = None, **plugin_kwargs) -> App:
    plugin_kwargs.setdefault("protected_tools", PROTECTED_TOOLS)
    plugin = AgentControlPlugin(**plugin_kwargs)  # (2) reads AGENTCONTROL_API_KEY / _API_URL
    return App(name="procurement_demo", root_agent=build_root_agent(model), plugins=[plugin])  # (3)
