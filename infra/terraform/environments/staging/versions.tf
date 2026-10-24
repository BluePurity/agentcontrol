terraform {
  # >= 1.9 for cross-variable validation (bq_location vs region).
  required_version = ">= 1.9"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.8"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.9"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
  # Required for APIs that bill/quota against a project when using user ADC (e.g. billing budgets).
  user_project_override = true
  billing_project       = var.project_id
}
