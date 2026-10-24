# Remote state in GCS (partial config: the bucket is supplied at init, never committed).
#
#   terraform init -backend-config="bucket=<PROJECT_ID>-agentcontrol-tfstate" -backend-config="prefix=agentcontrol/staging"
#
# scripts/deploy_gcp.sh does this (override the bucket with TF_STATE_BUCKET). Bootstrap the
# bucket once per project (labelled, versioned, uniform access, public access prevented):
#   gcloud storage buckets create gs://<PROJECT_ID>-agentcontrol-tfstate --project=<PROJECT_ID> \
#     --location=<REGION> --uniform-bucket-level-access --public-access-prevention \
#     --default-storage-class=STANDARD
#   gcloud storage buckets update gs://<PROJECT_ID>-agentcontrol-tfstate --versioning \
#     --update-labels=app=agentcontrol,component=tfstate,managed-by=manual
#
# State contains secrets (generated DB password, DATABASE_URL, key pepper): restrict bucket
# IAM to deployers only. For offline validation use: terraform init -backend=false
terraform {
  backend "gcs" {}
}
