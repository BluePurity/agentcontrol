# Alert policies: Cloud Run 5xx ratio, control-api p95 latency, Pub/Sub backlog age
# on the writer subscription, and any message in the DLQ.

variable "project_id" {
  type = string
}

variable "environment" {
  type = string
}

variable "notification_email" {
  description = "Optional email for alerts. Empty => policies are created without channels (visible in console only)."
  type        = string
  default     = ""
}

variable "run_services" {
  description = "Cloud Run service names watched for 5xx ratio."
  type        = list(string)
}

variable "api_service_name" {
  type = string
}

variable "writer_subscription" {
  type = string
}

variable "dlq_subscription" {
  type = string
}

variable "error_ratio_threshold" {
  type    = number
  default = 0.05
}

variable "api_p95_latency_ms" {
  type    = number
  default = 2000
}

variable "oldest_unacked_age_s" {
  type    = number
  default = 600
}

resource "google_monitoring_notification_channel" "email" {
  count = var.notification_email != "" ? 1 : 0

  project      = var.project_id
  display_name = "AgentControl ${var.environment} alerts"
  type         = "email"
  labels = {
    email_address = var.notification_email
  }
}

locals {
  channels = [for c in google_monitoring_notification_channel.email : c.id]
  svc_list = join(" OR ", [for s in var.run_services : "resource.labels.service_name = \"${s}\""])
}

resource "google_monitoring_alert_policy" "run_5xx_ratio" {
  project               = var.project_id
  display_name          = "[agentcontrol ${var.environment}] Cloud Run 5xx ratio > ${var.error_ratio_threshold * 100}%"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "5xx / all requests per service"
    condition_threshold {
      filter     = "resource.type = \"cloud_run_revision\" AND metric.type = \"run.googleapis.com/request_count\" AND metric.labels.response_code_class = \"5xx\" AND (${local.svc_list})"
      comparison = "COMPARISON_GT"
      # Ratio needs some traffic to be meaningful; 5 minutes smooths cold-start blips.
      threshold_value = var.error_ratio_threshold
      duration        = "300s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.labels.service_name"]
      }
      denominator_filter = "resource.type = \"cloud_run_revision\" AND metric.type = \"run.googleapis.com/request_count\" AND (${local.svc_list})"
      denominator_aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_RATE"
        cross_series_reducer = "REDUCE_SUM"
        group_by_fields      = ["resource.labels.service_name"]
      }
      trigger {
        count = 1
      }
    }
  }

  documentation {
    content   = "Server errors on AgentControl Cloud Run services. Check Cloud Logging for the service and request IDs."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "api_latency_p95" {
  project               = var.project_id
  display_name          = "[agentcontrol ${var.environment}] API p95 latency > ${var.api_p95_latency_ms}ms"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "p95 request latency"
    condition_threshold {
      filter          = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${var.api_service_name}\" AND metric.type = \"run.googleapis.com/request_latencies\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.api_p95_latency_ms
      duration        = "300s"
      aggregations {
        alignment_period     = "60s"
        per_series_aligner   = "ALIGN_PERCENTILE_95"
        cross_series_reducer = "REDUCE_MAX"
        group_by_fields      = ["resource.labels.service_name"]
      }
      trigger {
        count = 1
      }
    }
  }
}

resource "google_monitoring_alert_policy" "writer_backlog_age" {
  project               = var.project_id
  display_name          = "[agentcontrol ${var.environment}] events oldest unacked > ${var.oldest_unacked_age_s}s"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "oldest_unacked_message_age"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND resource.labels.subscription_id = \"${var.writer_subscription}\" AND metric.type = \"pubsub.googleapis.com/subscription/oldest_unacked_message_age\""
      comparison      = "COMPARISON_GT"
      threshold_value = var.oldest_unacked_age_s
      duration        = "300s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
      trigger {
        count = 1
      }
    }
  }

  documentation {
    content   = "event-writer is not keeping up or is failing (non-2xx). Analytics freshness is degraded; check event-writer logs and BigQuery quotas."
    mime_type = "text/markdown"
  }
}

resource "google_monitoring_alert_policy" "dlq_not_empty" {
  project               = var.project_id
  display_name          = "[agentcontrol ${var.environment}] events DLQ has messages"
  combiner              = "OR"
  notification_channels = local.channels

  conditions {
    display_name = "DLQ undelivered messages > 0"
    condition_threshold {
      filter          = "resource.type = \"pubsub_subscription\" AND resource.labels.subscription_id = \"${var.dlq_subscription}\" AND metric.type = \"pubsub.googleapis.com/subscription/num_undelivered_messages\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "60s"
      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_MAX"
      }
      trigger {
        count = 1
      }
    }
  }

  documentation {
    content   = "Poison messages reached the dead-letter topic after max delivery attempts. Inspect with: gcloud pubsub subscriptions pull ${var.dlq_subscription} --limit=10 (without --auto-ack)."
    mime_type = "text/markdown"
  }
}

output "notification_channel_ids" {
  value = local.channels
}

output "alert_policy_ids" {
  value = [
    google_monitoring_alert_policy.run_5xx_ratio.id,
    google_monitoring_alert_policy.api_latency_p95.id,
    google_monitoring_alert_policy.writer_backlog_age.id,
    google_monitoring_alert_policy.dlq_not_empty.id,
  ]
}
