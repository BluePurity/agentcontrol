# Offline plan tests (no GCP credentials): mock providers, `terraform test`.
#   terraform -chdir=infra/terraform/modules/stack init -backend=false
#   terraform -chdir=infra/terraform/modules/stack test

mock_provider "google" {
  mock_data "google_project" {
    defaults = {
      number = "123456789012"
    }
  }
  mock_resource "google_cloud_run_v2_service" {
    defaults = {
      uri = "https://mock-abc123-uc.a.run.app"
    }
  }
  mock_resource "google_sql_database_instance" {
    defaults = {
      connection_name = "agentcontrol-dev-123456:us-central1:agentcontrol-pg"
    }
  }
}

mock_provider "random" {}

variables {
  project_id                   = "agentcontrol-dev-123456"
  environment                  = "dev"
  region                       = "us-central1"
  bq_location                  = "US"
  api_max_instances            = 2
  writer_max_instances         = 2
  dashboard_max_instances      = 2
  db_tier                      = "db-g1-small"
  db_deletion_protection       = false
  bq_partition_expiration_days = 30
  bq_table_deletion_protection = false
}

run "dev_plan" {
  command = plan

  assert {
    condition     = local.db_max_connections == 2 * 10 + 10 + 10
    error_message = "max_connections must be api_max * (pool+overflow) + migrate pool + headroom"
  }
  assert {
    condition     = local.url.writer == "https://event-writer-123456789012.us-central1.run.app"
    error_message = "deterministic writer URL / push audience is wrong"
  }
  assert {
    condition     = jsondecode(local.api_env.CORS_ORIGINS) == ["https://dashboard-123456789012.us-central1.run.app"]
    error_message = "CORS_ORIGINS must be a JSON list containing the dashboard URL"
  }
  assert {
    condition     = local.api_env.AUTH_MODE == "firebase" && local.writer_env.AUTH_MODE == "firebase"
    error_message = "cloud services must use firebase auth"
  }
  assert {
    condition     = local.image.api == "us-docker.pkg.dev/cloudrun/container/hello"
    error_message = "null image_tag must use the placeholder image"
  }
}

run "image_tag_used" {
  command = plan
  variables {
    image_tag = "abc1234"
  }
  assert {
    condition     = local.image.writer == "us-central1-docker.pkg.dev/agentcontrol-dev-123456/agentcontrol/event-writer:abc1234"
    error_message = "image path from image_tag is wrong"
  }
}

run "refuses_production" {
  command = plan
  variables {
    environment = "production"
  }
  expect_failures = [var.environment]
}

run "refuses_prod" {
  command = plan
  variables {
    environment = "prod"
  }
  expect_failures = [var.environment]
}

run "rejects_incompatible_bq_location" {
  command = plan
  variables {
    region      = "europe-west1"
    bq_location = "US"
  }
  expect_failures = [var.bq_location]
}

run "allows_eu" {
  command = plan
  variables {
    region      = "europe-west1"
    bq_location = "EU"
  }
}

run "budget_disabled_by_default" {
  command = plan
  assert {
    condition     = length(module.budget) == 0
    error_message = "budget must be off unless billing_account and budget_amount are set"
  }
}

run "staging_with_budget_and_alerts" {
  command = plan
  variables {
    environment                   = "staging"
    api_max_instances             = 5
    db_tier                       = "db-custom-1-3840"
    db_deletion_protection        = true
    bq_table_deletion_protection  = true
    bq_partition_expiration_days  = 90
    cloud_run_deletion_protection = true
    alert_email                   = "alerts@example.com"
    billing_account               = "000000-000000-000000"
    budget_amount                 = 100
  }
  assert {
    condition     = length(module.budget) == 1
    error_message = "budget should be created when billing_account and budget_amount are set"
  }
  assert {
    condition     = local.db_max_connections == 5 * 10 + 10 + 10
    error_message = "staging max_connections sizing is wrong"
  }
}
