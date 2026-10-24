# Optional billing budget (requires billing.budgets.create on the billing account and
# billingbudgets.googleapis.com enabled on the ADC quota project).

variable "billing_account" {
  description = "Billing account ID (XXXXXX-XXXXXX-XXXXXX)."
  type        = string
}

variable "project_number" {
  type = string
}

variable "environment" {
  type = string
}

variable "amount" {
  description = "Monthly budget amount in currency_code units (you choose; no default is assumed)."
  type        = number
}

variable "currency_code" {
  type    = string
  default = "USD"
}

variable "notification_channel_ids" {
  type    = list(string)
  default = []
}

resource "google_billing_budget" "this" {
  billing_account = var.billing_account
  display_name    = "agentcontrol-${var.environment}"

  budget_filter {
    projects = ["projects/${var.project_number}"]
  }

  amount {
    specified_amount {
      currency_code = var.currency_code
      units         = tostring(floor(var.amount))
    }
  }

  threshold_rules {
    threshold_percent = 0.5
  }
  threshold_rules {
    threshold_percent = 0.9
  }
  threshold_rules {
    threshold_percent = 1.0
  }
  threshold_rules {
    threshold_percent = 1.0
    spend_basis       = "FORECASTED_SPEND"
  }

  dynamic "all_updates_rule" {
    for_each = length(var.notification_channel_ids) > 0 ? [1] : []
    content {
      monitoring_notification_channels = var.notification_channel_ids
      disable_default_iam_recipients   = false
    }
  }
}
