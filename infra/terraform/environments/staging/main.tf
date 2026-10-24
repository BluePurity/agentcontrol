module "agentcontrol" {
  source = "../../modules/stack"

  project_id  = var.project_id
  environment = var.environment
  region      = var.region
  bq_location = var.bq_location
  image_tag   = var.image_tag
  name_prefix = var.name_prefix
  labels      = var.labels

  api_min_instances       = var.api_min_instances
  api_max_instances       = var.api_max_instances
  writer_max_instances    = var.writer_max_instances
  dashboard_max_instances = var.dashboard_max_instances
  extra_cors_origins      = var.extra_cors_origins

  db_tier                       = var.db_tier
  db_deletion_protection        = var.db_deletion_protection
  cloud_run_deletion_protection = true
  db_availability_type          = "ZONAL" # set REGIONAL for HA (roughly doubles instance cost)
  db_backup_retained_count      = 14

  bq_partition_expiration_days = var.bq_partition_expiration_days
  bq_table_deletion_protection = var.bq_table_deletion_protection

  firebase_web_api_key = var.firebase_web_api_key
  alert_email          = var.alert_email
  billing_account      = var.billing_account
  budget_amount        = var.budget_amount
}
