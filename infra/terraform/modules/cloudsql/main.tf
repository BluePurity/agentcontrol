# Cloud SQL for PostgreSQL 16 (mutable control-plane state).
#
# Connectivity: Cloud Run's built-in Cloud SQL connection (managed Cloud SQL Auth Proxy,
# unix socket at /cloudsql/PROJECT:REGION:INSTANCE). The instance has a public IP but
# NO authorized networks, so the only way in is the IAM-authorized, TLS-encrypted
# connector (roles/cloudsql.client). This avoids a VPC/Serverless VPC Access connector
# in Phase 1. Private IP + Direct VPC egress is the hardening path (see README).
#
# DATABASE_URL format used by the apps:
#   postgresql+asyncpg://USER:PASS@/DB?host=/cloudsql/PROJECT:REGION:INSTANCE

variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "instance_name" {
  type    = string
  default = "agentcontrol-pg"
}

variable "tier" {
  description = "Machine tier. Shared-core tiers (db-f1-micro, db-g1-small) require edition ENTERPRISE and have no SLA."
  type        = string
}

variable "edition" {
  type    = string
  default = "ENTERPRISE"
  validation {
    condition     = contains(["ENTERPRISE", "ENTERPRISE_PLUS"], var.edition)
    error_message = "edition must be ENTERPRISE or ENTERPRISE_PLUS."
  }
}

variable "availability_type" {
  type    = string
  default = "ZONAL"
}

variable "disk_size_gb" {
  type    = number
  default = 10
}

variable "max_connections" {
  description = "Postgres max_connections flag. Size >= sum over services of max_instances * (DB_POOL_SIZE + DB_MAX_OVERFLOW) + migrate job + admin headroom."
  type        = number
}

variable "deletion_protection" {
  type = bool
}

variable "backup_retained_count" {
  type    = number
  default = 7
}

variable "point_in_time_recovery" {
  type    = bool
  default = true
}

variable "database_name" {
  type    = string
  default = "agentcontrol"
}

variable "user_name" {
  type    = string
  default = "agentcontrol_app"
}

variable "labels" {
  type    = map(string)
  default = {}
}

resource "google_sql_database_instance" "this" {
  project             = var.project_id
  name                = var.instance_name
  region              = var.region
  database_version    = "POSTGRES_16"
  deletion_protection = var.deletion_protection

  settings {
    tier              = var.tier
    edition           = var.edition
    availability_type = var.availability_type
    disk_type         = "PD_SSD"
    disk_size         = var.disk_size_gb
    disk_autoresize   = true
    user_labels       = var.labels

    # Cloud SQL's own deletion protection (API-level), in addition to Terraform's.
    deletion_protection_enabled = var.deletion_protection

    ip_configuration {
      ipv4_enabled = true # reachable only through the Cloud SQL connector (no authorized_networks)
      ssl_mode     = "ENCRYPTED_ONLY"
    }

    backup_configuration {
      enabled                        = true
      start_time                     = "03:00"
      point_in_time_recovery_enabled = var.point_in_time_recovery
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = var.backup_retained_count
        retention_unit   = "COUNT"
      }
    }

    maintenance_window {
      day          = 7
      hour         = 4
      update_track = "stable"
    }

    database_flags {
      name  = "max_connections"
      value = tostring(var.max_connections)
    }

    database_flags {
      name  = "log_min_duration_statement"
      value = "1000"
    }

    insights_config {
      query_insights_enabled  = true
      record_application_tags = false
      record_client_address   = false
    }
  }
}

resource "google_sql_database" "app" {
  project  = var.project_id
  instance = google_sql_database_instance.this.name
  name     = var.database_name
}

# Stored in state (see secrets module note). URL-safe charset avoids escaping in DATABASE_URL.
resource "random_password" "db" {
  length  = 32
  special = false
}

resource "google_sql_user" "app" {
  project  = var.project_id
  instance = google_sql_database_instance.this.name
  name     = var.user_name
  password = random_password.db.result
}

output "instance_name" {
  value = google_sql_database_instance.this.name
}

output "connection_name" {
  description = "PROJECT:REGION:INSTANCE"
  value       = google_sql_database_instance.this.connection_name
}

output "database_url" {
  description = "Unix-socket DATABASE_URL for Cloud Run's built-in Cloud SQL connection."
  value       = "postgresql+asyncpg://${google_sql_user.app.name}:${random_password.db.result}@/${google_sql_database.app.name}?host=/cloudsql/${google_sql_database_instance.this.connection_name}"
  sensitive   = true
}
