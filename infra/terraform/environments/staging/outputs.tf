output "control_api_url" {
  value = module.agentcontrol.control_api_url
}

output "event_writer_url" {
  value = module.agentcontrol.event_writer_url
}

output "dashboard_url" {
  value = module.agentcontrol.dashboard_url
}

output "deterministic_urls" {
  value = module.agentcontrol.deterministic_urls
}

output "pubsub_topic" {
  value = module.agentcontrol.pubsub_topic
}

output "pubsub_writer_subscription" {
  value = module.agentcontrol.pubsub_writer_subscription
}

output "pubsub_dlq_subscription" {
  value = module.agentcontrol.pubsub_dlq_subscription
}

output "bigquery_dataset" {
  value = module.agentcontrol.bigquery_dataset
}

output "bigquery_table" {
  value = module.agentcontrol.bigquery_table
}

output "sql_connection_name" {
  value = module.agentcontrol.sql_connection_name
}

output "db_max_connections" {
  value = module.agentcontrol.db_max_connections
}

output "service_account_emails" {
  value = module.agentcontrol.service_account_emails
}

output "artifact_registry" {
  value = module.agentcontrol.artifact_registry
}

output "build_source_bucket" {
  value = module.agentcontrol.build_source_bucket
}

output "migrate_job" {
  value = module.agentcontrol.migrate_job
}
