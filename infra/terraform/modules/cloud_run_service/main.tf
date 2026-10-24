# Generic Cloud Run (v2) service used for control-api, event-writer and dashboard.
#
# Image rollout ownership: Terraform sets the image on create (var.image), then
# Cloud Build owns rollouts (`gcloud run deploy --image`), so image changes are
# ignored here to stop `terraform apply` from rolling services back.

variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "name" {
  type = string
}

variable "image" {
  type = string
}

variable "service_account_email" {
  type = string
}

variable "ingress" {
  description = "INGRESS_TRAFFIC_ALL | INGRESS_TRAFFIC_INTERNAL_ONLY | INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"
  type        = string
  default     = "INGRESS_TRAFFIC_ALL"
}

variable "allow_unauthenticated" {
  description = "Grant roles/run.invoker to allUsers (app does its own auth)."
  type        = bool
  default     = false
}

variable "invoker_members" {
  description = "static_key => IAM member granted roles/run.invoker on this service."
  type        = map(string)
  default     = {}
}

variable "env" {
  type    = map(string)
  default = {}
}

variable "secret_env" {
  description = "ENV_NAME => Secret Manager secret_id (latest version)."
  type        = map(string)
  default     = {}
}

variable "cloudsql_instances" {
  description = "Connection names mounted at /cloudsql/<name> via the built-in Cloud SQL connector."
  type        = list(string)
  default     = []
}

variable "min_instances" {
  type    = number
  default = 0
}

variable "max_instances" {
  type = number
}

variable "concurrency" {
  type    = number
  default = 80
}

variable "cpu" {
  type    = string
  default = "1"
}

variable "memory" {
  type    = string
  default = "512Mi"
}

variable "cpu_idle" {
  description = "true = CPU only allocated during requests (request-based billing)."
  type        = bool
  default     = true
}

variable "timeout_seconds" {
  type    = number
  default = 60
}

variable "health_path" {
  description = "HTTP path for startup/liveness probes; null => TCP startup probe only."
  type        = string
  default     = "/healthz"
}

variable "deletion_protection" {
  type    = bool
  default = false
}

variable "labels" {
  type    = map(string)
  default = {}
}

resource "google_cloud_run_v2_service" "this" {
  project             = var.project_id
  name                = var.name
  location            = var.region
  ingress             = var.ingress
  labels              = var.labels
  deletion_protection = var.deletion_protection

  template {
    service_account                  = var.service_account_email
    max_instance_request_concurrency = var.concurrency
    timeout                          = "${var.timeout_seconds}s"
    labels                           = var.labels

    scaling {
      min_instance_count = var.min_instances
      max_instance_count = var.max_instances
    }

    dynamic "volumes" {
      for_each = length(var.cloudsql_instances) > 0 ? [1] : []
      content {
        name = "cloudsql"
        cloud_sql_instance {
          instances = var.cloudsql_instances
        }
      }
    }

    containers {
      image = var.image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = var.cpu
          memory = var.memory
        }
        cpu_idle          = var.cpu_idle
        startup_cpu_boost = true
      }

      dynamic "env" {
        for_each = var.env
        content {
          name  = env.key
          value = env.value
        }
      }

      dynamic "env" {
        for_each = var.secret_env
        content {
          name = env.key
          value_source {
            secret_key_ref {
              secret  = env.value
              version = "latest"
            }
          }
        }
      }

      dynamic "volume_mounts" {
        for_each = length(var.cloudsql_instances) > 0 ? [1] : []
        content {
          name       = "cloudsql"
          mount_path = "/cloudsql"
        }
      }

      dynamic "startup_probe" {
        for_each = var.health_path != null ? [1] : []
        content {
          initial_delay_seconds = 0
          period_seconds        = 3
          timeout_seconds       = 2
          failure_threshold     = 20
          http_get {
            path = var.health_path
            port = 8080
          }
        }
      }

      dynamic "startup_probe" {
        for_each = var.health_path == null ? [1] : []
        content {
          period_seconds    = 3
          timeout_seconds   = 2
          failure_threshold = 20
          tcp_socket {
            port = 8080
          }
        }
      }

      dynamic "liveness_probe" {
        for_each = var.health_path != null ? [1] : []
        content {
          period_seconds    = 30
          timeout_seconds   = 5
          failure_threshold = 3
          http_get {
            path = var.health_path
            port = 8080
          }
        }
      }
    }
  }

  traffic {
    type    = "TRAFFIC_TARGET_ALLOCATION_TYPE_LATEST"
    percent = 100
  }

  lifecycle {
    ignore_changes = [
      template[0].containers[0].image, # owned by Cloud Build after first create
      client,
      client_version,
    ]
  }
}

resource "google_cloud_run_v2_service_iam_member" "public" {
  count = var.allow_unauthenticated ? 1 : 0

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.this.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

resource "google_cloud_run_v2_service_iam_member" "invokers" {
  for_each = var.invoker_members

  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.this.name
  role     = "roles/run.invoker"
  member   = each.value
}

output "name" {
  value = google_cloud_run_v2_service.this.name
}

output "uri" {
  value = google_cloud_run_v2_service.this.uri
}

output "id" {
  value = google_cloud_run_v2_service.this.id
}
