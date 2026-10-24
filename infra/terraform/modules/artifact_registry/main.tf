variable "project_id" {
  type = string
}

variable "region" {
  type = string
}

variable "repository_id" {
  type    = string
  default = "agentcontrol"
}

variable "keep_recent_versions" {
  description = "Cleanup policy: number of most recent image versions to keep per package."
  type        = number
  default     = 20
}

variable "labels" {
  type    = map(string)
  default = {}
}

resource "google_artifact_registry_repository" "docker" {
  project       = var.project_id
  location      = var.region
  repository_id = var.repository_id
  format        = "DOCKER"
  description   = "AgentControl container images"
  labels        = var.labels

  docker_config {
    immutable_tags = false
  }

  # Keep the N most recent versions and delete untagged images older than 14 days.
  cleanup_policy_dry_run = false
  cleanup_policies {
    id     = "keep-recent"
    action = "KEEP"
    most_recent_versions {
      keep_count = var.keep_recent_versions
    }
  }
  cleanup_policies {
    id     = "delete-untagged"
    action = "DELETE"
    condition {
      tag_state  = "UNTAGGED"
      older_than = "1209600s"
    }
  }
}

output "repository_id" {
  value = google_artifact_registry_repository.docker.repository_id
}

output "repository_name" {
  value = google_artifact_registry_repository.docker.name
}

output "registry_url" {
  description = "Image prefix, e.g. us-central1-docker.pkg.dev/PROJECT/agentcontrol"
  value       = "${var.region}-docker.pkg.dev/${var.project_id}/${google_artifact_registry_repository.docker.repository_id}"
}
