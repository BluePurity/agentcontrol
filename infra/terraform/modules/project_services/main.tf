# Enables the Google APIs AgentControl needs. disable_on_destroy=false so a
# `terraform destroy` of one stack never turns off APIs other workloads use.

variable "project_id" {
  type = string
}

variable "enable_budget_api" {
  description = "Also enable billingbudgets.googleapis.com (only needed when a budget is configured)."
  type        = bool
  default     = false
}

locals {
  base_services = [
    "serviceusage.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "run.googleapis.com",
    "cloudbuild.googleapis.com",
    "artifactregistry.googleapis.com",
    "sqladmin.googleapis.com",
    "bigquery.googleapis.com",
    "bigquerystorage.googleapis.com",
    "pubsub.googleapis.com",
    "secretmanager.googleapis.com",
    "logging.googleapis.com",
    "monitoring.googleapis.com",
    "storage.googleapis.com",
    # Firebase Auth / Identity Platform (provider config itself is a manual step, see README).
    "identitytoolkit.googleapis.com",
  ]
  services = concat(local.base_services, var.enable_budget_api ? ["billingbudgets.googleapis.com"] : [])
}

resource "google_project_service" "this" {
  for_each = toset(local.services)

  project                    = var.project_id
  service                    = each.value
  disable_on_destroy         = false
  disable_dependent_services = false
}

output "enabled" {
  description = "Enabled service names (use as a dependency anchor)."
  value       = [for s in google_project_service.this : s.service]
}
