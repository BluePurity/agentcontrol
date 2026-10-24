-- Deduplicated read template for `agent_events_v1` (at-least-once ingestion => duplicates).
--
-- Why a template and not a VIEW: the table has require_partition_filter = TRUE and every
-- read must be bounded in time. A view cannot accept query parameters, so it cannot force
-- callers to supply bounds; and a ROW_NUMBER() inside a view is evaluated before outer
-- filters, so outer time predicates are not guaranteed to prune partitions. The control-api
-- builds the same CTE at runtime (BigQueryDialect.dedup_cte in
-- apps/api/agentcontrol_api/analytics/queries.py); this file is for ops/smoke checks.
--
-- Parameters (all REQUIRED; use --parameter, never string interpolation):
--   @org    STRING     organization_id
--   @proj   STRING     project_id
--   @start  TIMESTAMP  inclusive lower bound  (partition filter)
--   @end    TIMESTAMP  exclusive upper bound  (partition filter)
-- PROJECT_ID is a placeholder for a validated project ID.
--
-- Example:
--   sed "s/PROJECT_ID/my-project-123/g" infra/bigquery/dedup_query_template.sql | \
--   bq query --use_legacy_sql=false --maximum_bytes_billed=1000000000 \
--     --parameter=org:STRING:ORG_UUID --parameter=proj:STRING:PROJECT_UUID \
--     --parameter=start:TIMESTAMP:'2026-01-01 00:00:00' --parameter=end:TIMESTAMP:'2026-01-02 00:00:00'

WITH d AS (
  SELECT *
  FROM `PROJECT_ID.agentcontrol_analytics.agent_events_v1`
  WHERE organization_id = @org
    AND project_id = @proj
    AND event_timestamp >= @start   -- mandatory partition bounds
    AND event_timestamp < @end
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY organization_id, project_id, event_id
    ORDER BY ingested_at DESC
  ) = 1
)
SELECT
  event_type,
  COUNT(*) AS events,
  MAX(event_timestamp) AS last_event_at
FROM d
GROUP BY event_type
ORDER BY events DESC;
