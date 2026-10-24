# Event schema (schema_version = 1)

The source of truth is `agentcontrol_core/events.py` (SDK) and `agentcontrol_api/schemas/events.py`
(server, strict: unknown fields are rejected). `tests/contracts` checks that every SDK event type
validates on the server and that the BigQuery DDL, the Write API proto and the local table agree.

| Field | Set by | Notes |
|---|---|---|
| `event_id` | SDK | UUIDv7, generated once and reused across retries; the dedup key |
| `schema_version` | SDK | `1` |
| `event_timestamp` | SDK | UTC; rejected if more than 7 days old or more than 5 minutes in the future |
| `ingested_at` | server | |
| `organization_id`, `project_id`, `environment_id` | **server** (from key) | client values are discarded |
| `installation_id` | server | `uuid5(environment, source_name)`; `source_name` is the ADK app name |
| `agent_uid`, `parent_agent_uid` | **server** | `ag_` + sha256(project, environment, installation, agent_path) |
| `source_type` | SDK | `internal_sdk` (future: `website`, `api_gateway`) |
| `framework_name/version`, `sdk_version` | SDK | |
| `root_run_id` | SDK | ADK invocation id |
| `trace_id`, `span_id`, `parent_span_id` | SDK | run → agent → model/tool spans |
| `session_id_hash` | SDK | sha256-truncated ADK session id |
| `event_type` | SDK | see below |
| `tool_name`, `action`, `decision`, `reason_code`, `status` | SDK | decision ∈ `ALLOW`, `DENY`, `WOULD_DENY` |
| `model_name`, `input_tokens`, `output_tokens` | SDK | null when the model doesn't report usage |
| `estimated_cost_usd` | server | only when `MODEL_PRICING_USD_PER_1M` has the model |
| `duration_ms`, `error_type` | SDK | `error_type` is the exception class name only, never the message |
| `attributes_json` | SDK → server allowlist | ≤4 KB, typed allowlist, strings redacted; `agent_path`/`source_name` added by the server |

**Event types:** `agent_discovered`, `run_started`, `run_finished`, `agent_started`,
`agent_finished`, `agent_handoff`, `model_started`, `model_finished`, `tool_requested`,
`tool_allowed`, `tool_denied`, `tool_finished`, `error`, `sdk_health`.

**Observe mode:** `tool_denied` with `decision=WOULD_DENY` and `status=not_blocked`. The tool
ran, so a `tool_finished` follows.

**Limits:** 1 MB per request, 500 events per batch, 16 KB per event, 32 attribute keys. Content
previews are only stored if the SDK sets `capture_content=True` **and** the project has
`allow_content_capture`; they are capped at 512 characters and redacted.

**Batch response:** `202 {accepted, rejected, errors:[{index, event_id, code}]}`, or 422 when
every event in the batch was rejected. The SDK never retries 4xx responses.
