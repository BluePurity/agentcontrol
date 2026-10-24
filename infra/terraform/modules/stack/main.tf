# AgentControl Phase 1 stack: one call per environment (environments/dev, environments/staging).

data "google_project" "this" {
  project_id = var.project_id
}

locals {
  project_number = data.google_project.this.number
  # Standard labels on every labelable resource. In a shared GCP project these identify the
  # app (filter in console / `gcloud ... --filter=labels.app=agentcontrol`) and split billing
  # (Billing export: labels.app / labels.component / labels.cost-center).
  labels = merge({
    app        = "agentcontrol"
    env        = var.environment
    managed-by = "terraform"
    part-of    = "agentcontrol-platform"
    repo       = "bluepurity-agentcontrol"
  }, var.labels)

  # Every resource name starts with name_prefix so it is unambiguous next to other apps.
  p = var.name_prefix
  service_names = {
    api       = "${local.p}-api"
    writer    = "${local.p}-writer"
    dashboard = "${local.p}-dashboard"
  }

  # Deterministic Cloud Run URLs (https://SERVICE-PROJECT_NUMBER.REGION.run.app). Used where a
  # service needs another service's URL (or its own) in env, which would otherwise be a cycle.
  url = { for k, n in local.service_names : k => "https://${n}-${local.project_number}.${var.region}.run.app" }

  registry    = module.artifact_registry.registry_url
  placeholder = "us-docker.pkg.dev/cloudrun/container/hello"
  image = {
    api       = var.image_tag == null ? local.placeholder : "${local.registry}/control-api:${var.image_tag}"
    writer    = var.image_tag == null ? local.placeholder : "${local.registry}/event-writer:${var.image_tag}"
    dashboard = var.image_tag == null ? local.placeholder : "${local.registry}/dashboard:${var.image_tag}"
  }

  # Each control-api instance opens at most pool+overflow connections; the migrate job uses one
  # more pool. Cloud Run concurrency (80) is NOT the DB limit: excess requests queue on the pool.
  db_conns_per_instance = var.db_pool_size + var.db_max_overflow
  db_max_connections    = var.api_max_instances * local.db_conns_per_instance + local.db_conns_per_instance + var.db_connection_headroom

  firebase_auth_domain = var.firebase_auth_domain != "" ? var.firebase_auth_domain : "${var.project_id}.firebaseapp.com"

  secret_ids = {
    database_url = "agentcontrol-database-url"
    key_pepper   = "agentcontrol-key-pepper"
  }

  analytics_env = {
    APP_ENV             = var.environment
    LOG_LEVEL           = var.log_level
    AUTH_MODE           = "firebase"
    FIREBASE_PROJECT_ID = var.project_id
    ANALYTICS_BACKEND   = "bigquery"
    GCP_PROJECT_ID      = var.project_id
    BQ_DATASET          = module.bigquery.dataset_id
    BQ_TABLE            = module.bigquery.table_id
    BQ_LOCATION         = var.bq_location
    BQ_MAX_BYTES_BILLED = tostring(var.bq_max_bytes_billed)
  }

  api_env = merge(local.analytics_env, {
    EVENT_BUS       = "pubsub"
    PUBSUB_TOPIC    = module.pubsub.topic_id
    DB_POOL_SIZE    = tostring(var.db_pool_size)
    DB_MAX_OVERFLOW = tostring(var.db_max_overflow)
    CORS_ORIGINS    = jsonencode(distinct(concat([local.url.dashboard], var.extra_cors_origins)))
  })

  writer_env = merge(local.analytics_env, {
    BQ_WRITE_METHOD      = "storage_write"
    PUSH_AUDIENCE        = local.url.writer
    PUSH_SERVICE_ACCOUNT = module.service_accounts.emails["pubsub_push"]
  })

  dashboard_env = {
    API_URL                          = local.url.api
    HOSTNAME                         = "0.0.0.0" # Next.js standalone server bind address
    NEXT_PUBLIC_AUTH_MODE            = "firebase"
    NEXT_PUBLIC_FIREBASE_API_KEY     = var.firebase_web_api_key
    NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN = local.firebase_auth_domain
    NEXT_PUBLIC_FIREBASE_PROJECT_ID  = var.project_id
  }
}

# ------------------------------------------------------------- foundations ----
module "project_services" {
  source            = "../project_services"
  project_id        = var.project_id
  enable_budget_api = var.billing_account != ""
}

module "service_accounts" {
  source     = "../service_accounts"
  project_id = var.project_id
  depends_on = [module.project_services]
}

module "artifact_registry" {
  source        = "../artifact_registry"
  project_id    = var.project_id
  region        = var.region
  repository_id = var.artifact_repository_id
  labels        = merge(local.labels, { component = "registry" })
  depends_on    = [module.project_services]
}

resource "google_artifact_registry_repository_iam_member" "deployer_writer" {
  project    = var.project_id
  location   = var.region
  repository = module.artifact_registry.repository_id
  role       = "roles/artifactregistry.writer"
  member     = module.service_accounts.members["deployer"]
}

# Source staging bucket for `gcloud builds submit --gcs-source-staging-dir`, so the deployer SA
# only needs read access to this bucket instead of the project-wide default *_cloudbuild bucket.
resource "google_storage_bucket" "build_source" {
  project                     = var.project_id
  name                        = "${var.project_id}-${local.p}-build-src"
  location                    = var.region
  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"
  force_destroy               = true
  labels                      = merge(local.labels, { component = "build" })

  lifecycle_rule {
    condition {
      age = 7
    }
    action {
      type = "Delete"
    }
  }

  depends_on = [module.project_services]
}

resource "google_storage_bucket_iam_member" "deployer_source_reader" {
  bucket = google_storage_bucket.build_source.name
  role   = "roles/storage.objectViewer"
  member = module.service_accounts.members["deployer"]
}

# ---------------------------------------------------------------- data ----
module "cloudsql" {
  source                = "../cloudsql"
  project_id            = var.project_id
  region                = var.region
  tier                  = var.db_tier
  edition               = var.db_edition
  availability_type     = var.db_availability_type
  disk_size_gb          = var.db_disk_size_gb
  max_connections       = local.db_max_connections
  deletion_protection   = var.db_deletion_protection
  backup_retained_count = var.db_backup_retained_count
  labels                = merge(local.labels, { component = "database" })
  depends_on            = [module.project_services]
}

resource "random_password" "key_pepper" {
  length  = 48
  special = false
}

module "secrets" {
  source     = "../secrets"
  project_id = var.project_id
  labels     = merge(local.labels, { component = "secrets" })
  secrets = {
    (local.secret_ids.database_url) = { control_api = module.service_accounts.members["control_api"] }
    (local.secret_ids.key_pepper) = {
      control_api = module.service_accounts.members["control_api"]
      # event-writer loads the same Settings class, whose staging guard rejects the dev pepper.
      event_writer = module.service_accounts.members["event_writer"]
    }
  }
  values = {
    (local.secret_ids.database_url) = module.cloudsql.database_url
    (local.secret_ids.key_pepper)   = random_password.key_pepper.result
  }
  depends_on = [module.project_services]
}

module "bigquery" {
  source                    = "../bigquery"
  project_id                = var.project_id
  location                  = var.bq_location
  partition_expiration_days = var.bq_partition_expiration_days
  deletion_protection       = var.bq_table_deletion_protection
  writer_members            = { event_writer = module.service_accounts.members["event_writer"] }
  reader_members            = { control_api = module.service_accounts.members["control_api"] }
  labels                    = merge(local.labels, { component = "analytics" })
  depends_on                = [module.project_services]
}

module "pubsub" {
  source                     = "../pubsub"
  project_id                 = var.project_id
  project_number             = local.project_number
  push_endpoint              = "${module.event_writer.uri}/pubsub/push"
  push_audience              = local.url.writer
  push_service_account_email = module.service_accounts.emails["pubsub_push"]
  push_service_account_name  = module.service_accounts.names["pubsub_push"]
  publisher_members          = { control_api = module.service_accounts.members["control_api"] }
  topic_name                 = "${local.p}-events"
  dlq_topic_name             = "${local.p}-events-dlq"
  subscription_name          = "${local.p}-events-writer"
  labels                     = merge(local.labels, { component = "events" })
  depends_on                 = [module.project_services]
}

# ---------------------------------------------------------------- compute ----
module "control_api" {
  source                = "../cloud_run_service"
  project_id            = var.project_id
  region                = var.region
  name                  = local.service_names.api
  image                 = local.image.api
  service_account_email = module.service_accounts.emails["control_api"]
  ingress               = "INGRESS_TRAFFIC_ALL"
  allow_unauthenticated = true # SDKs + dashboard call it; the app enforces auth on every route
  env                   = local.api_env
  secret_env = {
    DATABASE_URL = module.secrets.secret_ids[local.secret_ids.database_url]
    KEY_PEPPER   = module.secrets.secret_ids[local.secret_ids.key_pepper]
  }
  cloudsql_instances  = [module.cloudsql.connection_name]
  min_instances       = var.api_min_instances
  max_instances       = var.api_max_instances
  concurrency         = var.api_concurrency
  memory              = "1Gi"
  health_path         = "/healthz"
  deletion_protection = var.cloud_run_deletion_protection
  labels              = merge(local.labels, { component = "api" })
  depends_on          = [module.secrets]
}

# Private worker: internal ingress (Pub/Sub push from the same project counts as internal),
# no allUsers, only the push SA may invoke.
module "event_writer" {
  source                = "../cloud_run_service"
  project_id            = var.project_id
  region                = var.region
  name                  = local.service_names.writer
  image                 = local.image.writer
  service_account_email = module.service_accounts.emails["event_writer"]
  ingress               = "INGRESS_TRAFFIC_INTERNAL_ONLY"
  allow_unauthenticated = false
  invoker_members       = { pubsub_push = module.service_accounts.members["pubsub_push"] }
  env                   = local.writer_env
  secret_env = {
    KEY_PEPPER = module.secrets.secret_ids[local.secret_ids.key_pepper]
  }
  min_instances       = var.writer_min_instances
  max_instances       = var.writer_max_instances
  concurrency         = var.writer_concurrency
  memory              = "1Gi"
  health_path         = "/healthz"
  deletion_protection = var.cloud_run_deletion_protection
  labels              = merge(local.labels, { component = "writer" })
  depends_on          = [module.secrets]
}

module "dashboard" {
  source                = "../cloud_run_service"
  project_id            = var.project_id
  region                = var.region
  name                  = local.service_names.dashboard
  image                 = local.image.dashboard
  service_account_email = module.service_accounts.emails["dashboard"]
  ingress               = "INGRESS_TRAFFIC_ALL"
  allow_unauthenticated = true
  env                   = local.dashboard_env
  min_instances         = var.dashboard_min_instances
  max_instances         = var.dashboard_max_instances
  concurrency           = 80
  memory                = "512Mi"
  health_path           = null # TCP startup probe; no assumption about a dashboard health route
  deletion_protection   = var.cloud_run_deletion_protection
  labels                = merge(local.labels, { component = "dashboard" })
  depends_on            = [module.project_services]
}

module "db_migrate" {
  source                = "../cloud_run_job"
  project_id            = var.project_id
  region                = var.region
  name                  = "${local.p}-db-migrate"
  image                 = local.image.api
  command               = ["alembic"]
  args                  = ["upgrade", "head"]
  service_account_email = module.service_accounts.emails["control_api"]
  env                   = { APP_ENV = var.environment, LOG_LEVEL = var.log_level }
  secret_env = {
    DATABASE_URL = module.secrets.secret_ids[local.secret_ids.database_url]
  }
  cloudsql_instances  = [module.cloudsql.connection_name]
  deletion_protection = var.cloud_run_deletion_protection
  labels              = merge(local.labels, { component = "migrate" })
  depends_on          = [module.secrets]
}

# ------------------------------------------------------------- monitoring ----
module "monitoring" {
  source              = "../monitoring"
  project_id          = var.project_id
  environment         = var.environment
  notification_email  = var.alert_email
  run_services        = values(local.service_names)
  api_service_name    = local.service_names.api
  writer_subscription = module.pubsub.subscription_name
  dlq_subscription    = module.pubsub.dlq_subscription_name
  api_p95_latency_ms  = var.api_p95_latency_ms
  depends_on          = [module.project_services]
}

module "budget" {
  count  = var.billing_account != "" && var.budget_amount != null ? 1 : 0
  source = "../budget"

  billing_account          = var.billing_account
  project_number           = local.project_number
  environment              = var.environment
  amount                   = var.budget_amount
  currency_code            = var.budget_currency
  notification_channel_ids = module.monitoring.notification_channel_ids
  depends_on               = [module.project_services]
}
