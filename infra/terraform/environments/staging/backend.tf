# Separate state per environment. Local state until the bucket is bootstrapped.
#
# Bootstrap (once per environment project; see infra/terraform/README.md):
#   gcloud storage buckets create gs://PROJECT_ID-tfstate --project=PROJECT_ID \
#     --location=US --uniform-bucket-level-access --public-access-prevention
#   gcloud storage buckets update gs://PROJECT_ID-tfstate --versioning
# Then uncomment, set the bucket, and run: terraform init -migrate-state
#
# State contains secrets (generated DB password, DATABASE_URL, key pepper): restrict
# bucket IAM to deployers only.
#
# terraform {
#   backend "gcs" {
#     bucket = "PROJECT_ID-tfstate"
#     prefix = "agentcontrol/staging"
#   }
# }
