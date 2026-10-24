# agent-events topic -> authenticated push subscription -> event-writer /pubsub/push,
# with exponential-backoff retries and a dead-letter topic.
#
# Message format published by control-api: JSON {"v":1,"rows":[...]} plus attributes.
# Push auth: Pub/Sub signs an OIDC token as `push_service_account_email` with
# audience = `push_audience`; Cloud Run IAM verifies it (only that SA has run.invoker
# on the writer) and the app may re-check aud/email via PUSH_AUDIENCE/PUSH_SERVICE_ACCOUNT.

variable "project_id" {
  type = string
}

variable "project_number" {
  type = string
}

variable "topic_name" {
  type    = string
  default = "agent-events"
}

variable "dlq_topic_name" {
  type    = string
  default = "agent-events-dlq"
}

variable "subscription_name" {
  type    = string
  default = "agent-events-writer"
}

variable "push_endpoint" {
  description = "Full push URL, e.g. https://event-writer-XXXX.a.run.app/pubsub/push"
  type        = string
}

variable "push_audience" {
  type = string
}

variable "push_service_account_email" {
  type = string
}

variable "push_service_account_name" {
  description = "Fully-qualified SA resource name (projects/P/serviceAccounts/EMAIL) for the token-creator grant."
  type        = string
}

variable "publisher_members" {
  description = "static_key => IAM member allowed to publish to the source topic (control-api SA)."
  type        = map(string)
}

variable "ack_deadline_seconds" {
  type    = number
  default = 60
}

variable "max_delivery_attempts" {
  type    = number
  default = 5
}

variable "message_retention" {
  description = "How long unacked messages are kept on the push subscription."
  type        = string
  default     = "604800s" # 7 days
}

variable "labels" {
  type    = map(string)
  default = {}
}

locals {
  pubsub_service_agent = "serviceAccount:service-${var.project_number}@gcp-sa-pubsub.iam.gserviceaccount.com"
}

resource "google_pubsub_topic" "events" {
  project = var.project_id
  name    = var.topic_name
  labels  = var.labels
}

resource "google_pubsub_topic" "dlq" {
  project                    = var.project_id
  name                       = var.dlq_topic_name
  labels                     = var.labels
  message_retention_duration = "604800s"
}

resource "google_pubsub_topic_iam_member" "publishers" {
  for_each = var.publisher_members

  project = var.project_id
  topic   = google_pubsub_topic.events.name
  role    = "roles/pubsub.publisher"
  member  = each.value
}

resource "google_pubsub_subscription" "writer_push" {
  project                    = var.project_id
  name                       = var.subscription_name
  topic                      = google_pubsub_topic.events.id
  labels                     = var.labels
  ack_deadline_seconds       = var.ack_deadline_seconds
  message_retention_duration = var.message_retention
  enable_message_ordering    = false

  expiration_policy {
    ttl = "" # never expire
  }

  push_config {
    push_endpoint = var.push_endpoint
    oidc_token {
      service_account_email = var.push_service_account_email
      audience              = var.push_audience
    }
    attributes = {
      x-goog-version = "v1"
    }
  }

  retry_policy {
    minimum_backoff = "10s"
    maximum_backoff = "600s"
  }

  dead_letter_policy {
    dead_letter_topic     = google_pubsub_topic.dlq.id
    max_delivery_attempts = var.max_delivery_attempts
  }

  depends_on = [
    google_pubsub_topic_iam_member.service_agent_dlq_publisher,
    google_service_account_iam_member.service_agent_token_creator,
  ]
}

# Pull subscription to inspect/replay poison messages.
resource "google_pubsub_subscription" "dlq_inspect" {
  project                    = var.project_id
  name                       = "${var.dlq_topic_name}-inspect"
  topic                      = google_pubsub_topic.dlq.id
  labels                     = var.labels
  ack_deadline_seconds       = 60
  message_retention_duration = "604800s"

  expiration_policy {
    ttl = ""
  }
}

# ---- Pub/Sub service agent IAM (required for dead-lettering and OIDC push) ----
resource "google_pubsub_topic_iam_member" "service_agent_dlq_publisher" {
  project = var.project_id
  topic   = google_pubsub_topic.dlq.name
  role    = "roles/pubsub.publisher"
  member  = local.pubsub_service_agent
}

resource "google_pubsub_subscription_iam_member" "service_agent_source_subscriber" {
  project      = var.project_id
  subscription = google_pubsub_subscription.writer_push.name
  role         = "roles/pubsub.subscriber"
  member       = local.pubsub_service_agent
}

# Needed for projects created before 2021-04-08; harmless otherwise.
resource "google_service_account_iam_member" "service_agent_token_creator" {
  service_account_id = var.push_service_account_name
  role               = "roles/iam.serviceAccountTokenCreator"
  member             = local.pubsub_service_agent
}

output "topic_id" {
  description = "projects/P/topics/agent-events (PUBSUB_TOPIC)"
  value       = google_pubsub_topic.events.id
}

output "topic_name" {
  value = google_pubsub_topic.events.name
}

output "dlq_topic_id" {
  value = google_pubsub_topic.dlq.id
}

output "subscription_name" {
  value = google_pubsub_subscription.writer_push.name
}

output "dlq_subscription_name" {
  value = google_pubsub_subscription.dlq_inspect.name
}
