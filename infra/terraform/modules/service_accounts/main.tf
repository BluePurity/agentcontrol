# Runtime + deploy identities. Resource-scoped grants (topic, dataset, secrets,
# Cloud Run services, AR repo) live next to the resources they protect; only
# grants that can't be narrowed below the project are made here.

variable "project_id" {
  type = string
}

variable "prefix" {
  description = "account_id prefix (account ids must be 6-30 chars)."
  type        = string
  default     = "agentctl-"
}

locals {
  accounts = {
    control_api  = { id = "${var.prefix}control-api", name = "AgentControl control-api runtime" }
    event_writer = { id = "${var.prefix}event-writer", name = "AgentControl event-writer runtime" }
    dashboard    = { id = "${var.prefix}dashboard", name = "AgentControl dashboard runtime (no GCP data access)" }
    pubsub_push  = { id = "${var.prefix}pubsub-push", name = "Pub/Sub push OIDC identity for event-writer" }
    deployer     = { id = "${var.prefix}cloudbuild-deployer", name = "Cloud Build deployer (build, migrate, deploy)" }
  }
}

resource "google_service_account" "this" {
  for_each = local.accounts

  project      = var.project_id
  account_id   = each.value.id
  display_name = each.value.name
}

# ---- project-level grants that have no narrower scope --------------------------
# control-api: run BigQuery query jobs for dashboard analytics (job creation is project-scoped;
# table read access is granted on the dataset only).
resource "google_project_iam_member" "api_bq_job_user" {
  project = var.project_id
  role    = "roles/bigquery.jobUser"
  member  = google_service_account.this["control_api"].member
}

# control-api: connect through the Cloud SQL connector (instance-level IAM is not available).
resource "google_project_iam_member" "api_sql_client" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = google_service_account.this["control_api"].member
}

# Runtime log/metric writes (Cloud Run captures stdout without these, but client libraries
# that write directly, e.g. structured logging, need them).
resource "google_project_iam_member" "runtime_log_writer" {
  for_each = toset(["control_api", "event_writer", "dashboard"])

  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.this[each.value].member
}

# Deployer: deploy services / update+execute the migrate job.
resource "google_project_iam_member" "deployer_run_developer" {
  project = var.project_id
  role    = "roles/run.developer"
  member  = google_service_account.this["deployer"].member
}

resource "google_project_iam_member" "deployer_log_writer" {
  project = var.project_id
  role    = "roles/logging.logWriter"
  member  = google_service_account.this["deployer"].member
}

# Deployer may "act as" the runtime identities when deploying them (not as itself or push SA).
resource "google_service_account_iam_member" "deployer_acts_as_runtime" {
  for_each = toset(["control_api", "event_writer", "dashboard"])

  service_account_id = google_service_account.this[each.value].name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.this["deployer"].member
}

output "emails" {
  value = { for k, sa in google_service_account.this : k => sa.email }
}

output "members" {
  value = { for k, sa in google_service_account.this : k => sa.member }
}

output "names" {
  value = { for k, sa in google_service_account.this : k => sa.name }
}

output "ids" {
  value = { for k, sa in google_service_account.this : k => sa.id }
}
