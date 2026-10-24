# Analytics dataset + raw event table (spec section 5.2).
# Schema must stay in lockstep with BQ_SCHEMA in
# apps/api/agentcontrol_api/analytics/sinks.py (the Storage Write API proto is built from it)
# and with infra/bigquery/agent_events_v1.sql.
#
# Dedup: we deliberately do NOT create a dedup VIEW. A view over a
# require_partition_filter table cannot take query parameters, so it can't enforce the
# caller's time bounds; filters pushed through a view that applies ROW_NUMBER() before
# the WHERE are not guaranteed to prune partitions. Reads use the parameterized template
# in infra/bigquery/dedup_query_template.sql (same CTE as BigQueryDialect.dedup_cte).

variable "project_id" {
  type = string
}

variable "location" {
  description = "BigQuery location (multi-region US/EU or a region). Must be compatible with the Cloud Run/Cloud SQL region for residency."
  type        = string
}

variable "dataset_id" {
  type    = string
  default = "agentcontrol_analytics"
}

variable "table_id" {
  type    = string
  default = "agent_events_v1"
}

variable "partition_expiration_days" {
  description = "Raw event retention; partitions older than this are deleted automatically."
  type        = number
  validation {
    condition     = var.partition_expiration_days >= 1
    error_message = "partition_expiration_days must be >= 1."
  }
}

variable "deletion_protection" {
  type = bool
}

variable "writer_members" {
  description = "static_key => IAM member granted roles/bigquery.dataEditor on the dataset (event-writer)."
  type        = map(string)
}

variable "reader_members" {
  description = "static_key => IAM member granted roles/bigquery.dataViewer on the dataset (control-api)."
  type        = map(string)
}

variable "labels" {
  type    = map(string)
  default = {}
}

locals {
  # name, type, mode — order matches BQ_SCHEMA in sinks.py.
  columns = [
    ["event_id", "STRING", "REQUIRED"],
    ["schema_version", "INT64", "REQUIRED"],
    ["event_timestamp", "TIMESTAMP", "REQUIRED"],
    ["ingested_at", "TIMESTAMP", "NULLABLE"],
    ["organization_id", "STRING", "REQUIRED"],
    ["project_id", "STRING", "REQUIRED"],
    ["environment_id", "STRING", "NULLABLE"],
    ["installation_id", "STRING", "NULLABLE"],
    ["source_type", "STRING", "REQUIRED"],
    ["framework_name", "STRING", "NULLABLE"],
    ["framework_version", "STRING", "NULLABLE"],
    ["sdk_version", "STRING", "NULLABLE"],
    ["agent_uid", "STRING", "NULLABLE"],
    ["parent_agent_uid", "STRING", "NULLABLE"],
    ["root_run_id", "STRING", "NULLABLE"],
    ["session_id_hash", "STRING", "NULLABLE"],
    ["trace_id", "STRING", "NULLABLE"],
    ["span_id", "STRING", "NULLABLE"],
    ["parent_span_id", "STRING", "NULLABLE"],
    ["event_type", "STRING", "REQUIRED"],
    ["tool_name", "STRING", "NULLABLE"],
    ["action", "STRING", "NULLABLE"],
    ["decision", "STRING", "NULLABLE"],
    ["reason_code", "STRING", "NULLABLE"],
    ["status", "STRING", "NULLABLE"],
    ["model_name", "STRING", "NULLABLE"],
    ["duration_ms", "FLOAT64", "NULLABLE"],
    ["input_tokens", "INT64", "NULLABLE"],
    ["output_tokens", "INT64", "NULLABLE"],
    ["estimated_cost_usd", "NUMERIC", "NULLABLE"],
    ["error_type", "STRING", "NULLABLE"],
    ["attributes_json", "JSON", "NULLABLE"],
  ]
  schema = [for c in local.columns : { name = c[0], type = c[1], mode = c[2] }]
}

resource "google_bigquery_dataset" "analytics" {
  project                    = var.project_id
  dataset_id                 = var.dataset_id
  location                   = var.location
  description                = "AgentControl analytics (append-only, at-least-once; read via dedup template)."
  labels                     = var.labels
  delete_contents_on_destroy = false
}

resource "google_bigquery_table" "events" {
  project             = var.project_id
  dataset_id          = google_bigquery_dataset.analytics.dataset_id
  table_id            = var.table_id
  description         = "Raw agent events v1. Partitioned by DATE(event_timestamp); partition filter required."
  labels              = var.labels
  deletion_protection = var.deletion_protection
  schema              = jsonencode(local.schema)

  time_partitioning {
    type          = "DAY"
    field         = "event_timestamp"
    expiration_ms = var.partition_expiration_days * 24 * 60 * 60 * 1000
  }

  require_partition_filter = true
  clustering               = ["organization_id", "project_id", "agent_uid", "event_type"]
}

resource "google_bigquery_dataset_iam_member" "writers" {
  for_each = var.writer_members

  project    = var.project_id
  dataset_id = google_bigquery_dataset.analytics.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = each.value
}

resource "google_bigquery_dataset_iam_member" "readers" {
  for_each = var.reader_members

  project    = var.project_id
  dataset_id = google_bigquery_dataset.analytics.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = each.value
}

output "dataset_id" {
  value = google_bigquery_dataset.analytics.dataset_id
}

output "table_id" {
  value = google_bigquery_table.events.table_id
}

output "table_fqn" {
  value = "${var.project_id}.${google_bigquery_dataset.analytics.dataset_id}.${google_bigquery_table.events.table_id}"
}
