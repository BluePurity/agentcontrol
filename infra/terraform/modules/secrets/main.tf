# Secret Manager secrets with Terraform-managed versions.
#
# NOTE: secret values passed here (generated DB password, assembled DATABASE_URL,
# key pepper) are stored in Terraform state in plaintext. Protect the state bucket
# (uniform access, no public access, versioning, restricted IAM, CMEK if required).
# Terraform >= 1.11 supports write-only `secret_data_wo`; it is not used here because the
# generating `random_password` resources would still be in state anyway.

variable "project_id" {
  type = string
}

variable "secrets" {
  description = "secret_id => { static_key => IAM member } granted roles/secretmanager.secretAccessor. Keys must be known at plan time (members may not be)."
  type        = map(map(string))
}

variable "values" {
  description = "secret_id => secret payload. Must have exactly the keys of var.secrets."
  type        = map(string)
  sensitive   = true
}

variable "labels" {
  type    = map(string)
  default = {}
}

resource "google_secret_manager_secret" "this" {
  for_each = var.secrets

  project   = var.project_id
  secret_id = each.key
  labels    = var.labels

  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "this" {
  for_each = var.secrets

  secret      = google_secret_manager_secret.this[each.key].id
  secret_data = var.values[each.key]
}

locals {
  bindings = merge([
    for sid, members in var.secrets : {
      for k, m in members : "${sid}|${k}" => { secret = sid, member = m }
    }
  ]...)
}

resource "google_secret_manager_secret_iam_member" "accessor" {
  for_each = local.bindings

  project   = var.project_id
  secret_id = google_secret_manager_secret.this[each.value.secret].secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = each.value.member
}

output "secret_ids" {
  value = { for k, s in google_secret_manager_secret.this : k => s.secret_id }
}

output "version_ids" {
  description = "Depend on these so services start only after a version exists."
  value       = { for k, v in google_secret_manager_secret_version.this : k => v.id }
}

output "accessor_binding_ids" {
  description = "Depend on these so services start only after IAM is in place."
  value       = [for b in google_secret_manager_secret_iam_member.accessor : b.id]
}
