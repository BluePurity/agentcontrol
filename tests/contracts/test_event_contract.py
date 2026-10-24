"""Cross-component contracts: SDK wire format == server contract == storage schemas."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from agentcontrol_api.analytics.sinks import BQ_SCHEMA
from agentcontrol_api.models import ANALYTICS_COLUMNS
from agentcontrol_api.schemas.events import IngestEvent
from agentcontrol_core import EVENT_TYPES, Event

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("event_type", sorted(EVENT_TYPES))
def test_every_sdk_event_type_validates_on_server(event_type):
    wire = Event(event_type=event_type, agent_path="root/a", trace_id="t", span_id="s", root_run_id="e-1",
                 decision="DENY", reason_code="MISSING_PERMISSION", status="blocked", duration_ms=1.5,
                 attributes={"mode": "enforce"}).to_wire(framework_name="google_adk", framework_version="2.13.0",
                                                         source_name="app")
    IngestEvent.model_validate(wire)


def test_storage_schemas_agree():
    assert [n for n, _ in BQ_SCHEMA] == list(ANALYTICS_COLUMNS)
    ddl = (ROOT / "infra/bigquery/agent_events_v1.sql").read_text()
    ddl_cols = re.findall(r"^\s+([a-z_]+)\s+(STRING|INT64|TIMESTAMP|FLOAT64|NUMERIC|JSON)", ddl, re.M)
    assert [(c, t) for c, t in ddl_cols] == BQ_SCHEMA


def test_spec_envelope_example_is_accepted():
    example = {"event_id": "550e8400-e29b-41d4-a716-446655440000", "schema_version": 1,
               "event_timestamp": "2026-10-24T04:30:00Z", "source_type": "internal_sdk",
               "framework_name": "google_adk", "sdk_version": "0.1.0", "agent_path": "root/invoice_agent",
               "root_run_id": "run-001", "trace_id": "trace-001", "span_id": "span-003",
               "parent_span_id": "span-002", "event_type": "tool_denied", "tool_name": "execute_payment",
               "action": "payment.execute", "decision": "DENY", "reason_code": "MISSING_PERMISSION",
               "status": "blocked", "duration_ms": 12.5, "attributes": {"resource_type": "invoice"}}
    IngestEvent.model_validate(example)
