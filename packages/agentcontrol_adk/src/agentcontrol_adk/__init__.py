"""AgentControl integration for Google ADK."""

from agentcontrol_core import Protect

from .discovery import discover_tree
from .plugin import AgentControlPlugin

__all__ = ["AgentControlPlugin", "Protect", "discover_tree"]
