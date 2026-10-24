-- AgentControl raw analytics table (spec section 5.2). Terraform creates the same table
-- (infra/terraform/modules/bigquery); this DDL is the reviewable source of truth / manual fallback.
--
-- PROJECT_ID is a placeholder. Substitute a *validated* GCP project ID before running, e.g.:
--   sed "s/PROJECT_ID/my-project-123/g" infra/bigquery/agent_events_v1.sql | bq query --use_legacy_sql=false
-- Column order/types must match BQ_SCHEMA in apps/api/agentcontrol_api/analytics/sinks.py.
-- Retention: set partition_expiration_days per environment (dev 30, staging 90 by default).

CREATE SCHEMA IF NOT EXISTS `PROJECT_ID.agentcontrol_analytics`
OPTIONS (location = 'US');

CREATE TABLE IF NOT EXISTS `PROJECT_ID.agentcontrol_analytics.agent_events_v1` (
  event_id STRING NOT NULL,
  schema_version INT64 NOT NULL,
  event_timestamp TIMESTAMP NOT NULL,
  ingested_at TIMESTAMP,
  organization_id STRING NOT NULL,
  project_id STRING NOT NULL,
  environment_id STRING,
  installation_id STRING,
  source_type STRING NOT NULL,
  framework_name STRING,
  framework_version STRING,
  sdk_version STRING,
  agent_uid STRING,
  parent_agent_uid STRING,
  root_run_id STRING,
  session_id_hash STRING,
  trace_id STRING,
  span_id STRING,
  parent_span_id STRING,
  event_type STRING NOT NULL,
  tool_name STRING,
  action STRING,
  decision STRING,
  reason_code STRING,
  status STRING,
  model_name STRING,
  duration_ms FLOAT64,
  input_tokens INT64,
  output_tokens INT64,
  estimated_cost_usd NUMERIC,
  error_type STRING,
  attributes_json JSON
)
PARTITION BY DATE(event_timestamp)
CLUSTER BY organization_id, project_id, agent_uid, event_type
OPTIONS (
  require_partition_filter = TRUE,
  partition_expiration_days = 30
);
