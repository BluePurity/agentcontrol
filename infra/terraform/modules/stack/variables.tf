# ---------------------------------------------------------------- identity ----
variable "project_id" {
  description = "GCP project for this environment (one project per environment is recommended)."
  type        = string
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{4,28}[a-z0-9]$", var.project_id))
    error_message = "project_id must be a valid GCP project ID."
  }
}

variable "environment" {
  description = "Phase 1 environments only: dev | staging. Production provisioning is refused on purpose."
  type        = string
  validation {
    condition     = contains(["dev", "staging"], var.environment) && !can(regex("(?i)prod", var.environment))
    error_message = "environment must be \"dev\" or \"staging\". Production (prod/production/...) is not allowed in Phase 1."
  }
}

variable "region" {
  description = "Region for Cloud Run, Cloud SQL, Artifact Registry (example: us-central1). Confirm data-residency requirements first."
  type        = string
}

variable "bq_location" {
  description = "BigQuery dataset location (example: US). Must be the multi-region containing var.region, or var.region itself."
  type        = string
  validation {
    # US multi-region <-> us-*/northamerica-* regions, EU multi-region <-> europe-* regions,
    # otherwise the dataset must be in exactly var.region. Cross-variable validation needs TF >= 1.9.
    condition = (
      (upper(var.bq_location) == "US" && can(regex("^(us|northamerica)-", var.region))) ||
      (upper(var.bq_location) == "EU" && can(regex("^europe-", var.region))) ||
      lower(var.bq_location) == lower(var.region)
    )
    error_message = "bq_location is not compatible with region: use US for us-*/northamerica-*, EU for europe-*, or the same region."
  }
}

variable "labels" {
  description = "Extra labels merged onto every resource (e.g. team, owner, cost-center). Lowercase keys/values, [a-z0-9_-]."
  type        = map(string)
  default     = {}
  validation {
    condition     = alltrue([for k, v in var.labels : can(regex("^[a-z][a-z0-9_-]{0,62}$", k)) && can(regex("^[a-z0-9_-]{0,63}$", v))])
    error_message = "GCP labels: keys/values lowercase letters, digits, '_' or '-' (keys start with a letter, max 63)."
  }
}

variable "name_prefix" {
  description = "Prefix for every resource name (services, job, topics, buckets). Keeps names unique in shared projects."
  type        = string
  default     = "agentcontrol"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,20}$", var.name_prefix))
    error_message = "name_prefix: 3-21 chars, lowercase letters, digits, '-'."
  }
}

# ------------------------------------------------------------------ images ----
variable "image_tag" {
  description = "Initial image tag for the three services + migrate job. null => public placeholder image (first apply, before Cloud Build has pushed anything). After creation, Cloud Build owns image rollouts."
  type        = string
  default     = null
}

variable "artifact_repository_id" {
  type    = string
  default = "agentcontrol"
}

# --------------------------------------------------------------- cloud run ----
variable "api_min_instances" {
  type    = number
  default = 0
}

variable "api_max_instances" {
  description = "Also drives Cloud SQL max_connections (see locals.db_max_connections)."
  type        = number
}

variable "api_concurrency" {
  description = "Requests per instance. Each instance holds at most DB_POOL_SIZE+DB_MAX_OVERFLOW DB connections; extra concurrent requests wait on the pool (pool_timeout)."
  type        = number
  default     = 80
}

variable "writer_max_instances" {
  type = number
}

variable "writer_concurrency" {
  type    = number
  default = 20
}

variable "dashboard_min_instances" {
  type    = number
  default = 0
}

variable "dashboard_max_instances" {
  type = number
}

variable "writer_min_instances" {
  type    = number
  default = 0
}

variable "cloud_run_deletion_protection" {
  type    = bool
  default = false
}

variable "extra_cors_origins" {
  description = "Additional allowed browser origins (custom domains). The dashboard run.app URL is always included."
  type        = list(string)
  default     = []
}

variable "log_level" {
  type    = string
  default = "INFO"
}

# --------------------------------------------------------------- cloud sql ----
variable "db_tier" {
  type = string
}

variable "db_edition" {
  type    = string
  default = "ENTERPRISE"
}

variable "db_availability_type" {
  type    = string
  default = "ZONAL"
}

variable "db_disk_size_gb" {
  type    = number
  default = 10
}

variable "db_pool_size" {
  type    = number
  default = 5
}

variable "db_max_overflow" {
  type    = number
  default = 5
}

variable "db_connection_headroom" {
  description = "Connections reserved for admin/maintenance on top of app pools."
  type        = number
  default     = 10
}

variable "db_deletion_protection" {
  type = bool
}

variable "db_backup_retained_count" {
  type    = number
  default = 7
}

# ---------------------------------------------------------------- bigquery ----
variable "bq_partition_expiration_days" {
  type = number
}

variable "bq_table_deletion_protection" {
  type = bool
}

variable "bq_max_bytes_billed" {
  description = "Per-query cap for dashboard analytics queries (BQ_MAX_BYTES_BILLED)."
  type        = number
  default     = 1000000000
}

# ---------------------------------------------------------------- firebase ----
variable "firebase_web_api_key" {
  description = "Firebase web API key (public identifier, not a secret). Baked into the dashboard at build time; also set at runtime."
  type        = string
  default     = ""
}

variable "firebase_auth_domain" {
  description = "Defaults to PROJECT_ID.firebaseapp.com."
  type        = string
  default     = ""
}

# -------------------------------------------------------------- monitoring ----
variable "alert_email" {
  type    = string
  default = ""
}

variable "api_p95_latency_ms" {
  type    = number
  default = 2000
}

variable "billing_account" {
  description = "Set to create a budget alert (disabled when empty)."
  type        = string
  default     = ""
}

variable "budget_amount" {
  description = "Monthly budget amount; required when billing_account is set."
  type        = number
  default     = null
}

variable "budget_currency" {
  type    = string
  default = "USD"
}
