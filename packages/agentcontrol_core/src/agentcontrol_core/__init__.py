"""AgentControl core SDK (framework neutral)."""

from .client import AgentControlClient, ClientOptions
from .events import EVENT_TYPES, Event
from .policy import Decision, Protect, ProtectedTool, ProtectionConfig
from .redact import hash_id, redact_text, sanitize_label
from .transport import EventTransport
from .version import SCHEMA_VERSION, SDK_VERSION

__all__ = [
    "EVENT_TYPES",
    "SCHEMA_VERSION",
    "SDK_VERSION",
    "AgentControlClient",
    "ClientOptions",
    "Decision",
    "Event",
    "EventTransport",
    "Protect",
    "ProtectedTool",
    "ProtectionConfig",
    "hash_id",
    "redact_text",
    "sanitize_label",
]
