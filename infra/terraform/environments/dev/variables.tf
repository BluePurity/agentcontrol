variable "project_id" {
  description = "GCP project ID for the dev environment."
  type        = string
}

variable "environment" {
  description = "Must be \"dev\" for this root; production names are refused by the stack module."
  type        = string
  default     = "dev"
  validation {
    condition     = var.environment == "dev"
    error_message = "This root module only provisions the dev environment."
  }
}

variable "region" {
  description = "Example: us-central1. Must be compatible with bq_location."
  type        = string
  default     = "us-central1"
}

variable "bq_location" {
  description = "Example: US (multi-region containing us-central1)."
  type        = string
  default     = "US"
}

variable "image_tag" {
  description = "Initial image tag (null => placeholder image on first apply; Cloud Build owns rollouts afterwards)."
  type        = string
  default     = null
}

variable "api_max_instances" {
  type    = number
  default = 2
}

variable "writer_max_instances" {
  type    = number
  default = 2
}

variable "dashboard_max_instances" {
  type    = number
  default = 2
}

variable "api_min_instances" {
  type    = number
  default = 0
}

variable "db_tier" {
  type    = string
  default = "db-g1-small"
}

variable "db_deletion_protection" {
  type    = bool
  default = false
}

variable "bq_partition_expiration_days" {
  type    = number
  default = 30
}

variable "bq_table_deletion_protection" {
  type    = bool
  default = false
}

variable "extra_cors_origins" {
  type    = list(string)
  default = []
}

variable "firebase_web_api_key" {
  type    = string
  default = ""
}

variable "alert_email" {
  type    = string
  default = ""
}

variable "billing_account" {
  description = "Empty disables the budget."
  type        = string
  default     = ""
}

variable "budget_amount" {
  type    = number
  default = null
}

variable "name_prefix" {
  description = "Prefix for all resource names (shared-project safety)."
  type        = string
  default     = "agentcontrol"
}

variable "labels" {
  description = "Extra labels on every resource, e.g. { team = \"pre-sales\", owner = \"dezoko\", cost-center = \"agentcontrol\" }."
  type        = map(string)
  default     = {}
}
