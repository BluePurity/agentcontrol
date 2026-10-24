output "control_api_url" {
  value = module.control_api.uri
}

output "event_writer_url" {
  value = module.event_writer.uri
}

output "dashboard_url" {
  value = module.dashboard.uri
}

output "deterministic_urls" {
  description = "PROJECT_NUMBER-based run.app URLs used in env vars / push audience."
  value       = local.url
}

output "pubsub_topic" {
  value = module.pubsub.topic_id
}

output "pubsub_writer_subscription" {
  value = module.pubsub.subscription_name
}

output "pubsub_dlq_subscription" {
  value = module.pubsub.dlq_subscription_name
}

output "bigquery_dataset" {
  value = module.bigquery.dataset_id
}

output "bigquery_table" {
  value = module.bigquery.table_fqn
}

output "sql_connection_name" {
  value = module.cloudsql.connection_name
}

output "db_max_connections" {
  value = local.db_max_connections
}

output "service_account_emails" {
  value = module.service_accounts.emails
}

output "artifact_registry" {
  value = module.artifact_registry.registry_url
}

output "build_source_bucket" {
  value = google_storage_bucket.build_source.name
}

output "migrate_job" {
  value = module.db_migrate.name
}
