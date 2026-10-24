#!/usr/bin/env bash
# Deploy AgentControl to a Phase 1 GCP environment (dev | staging).
# Default is a DRY RUN that prints every command; pass --apply to execute.
set -euo pipefail

usage() {
  cat <<'USAGE'
Usage: scripts/deploy_gcp.sh ENV [--dry-run | --apply] [options]

  ENV                 dev | staging   (prod/production are refused in Phase 1)
  --dry-run           print commands only (default)
  --apply             execute commands
  --project ID        GCP project (default: $GCP_PROJECT_ID, else project_id from terraform.tfvars)
  --region REGION     default: $GCP_REGION or us-central1
  --repo NAME         Artifact Registry repo (default: agentcontrol)
  --skip-terraform    skip terraform init/plan/apply
  --skip-build        skip Cloud Build (then the migrate job is executed directly)
  --skip-smoke        skip scripts/smoke_gcp.sh
  -h, --help          this help

Steps (in order):
  1. terraform -chdir=infra/terraform/environments/ENV init / plan -out / apply
  2. gcloud builds submit (infra/cloudbuild/cloudbuild.yaml): build + push 3 images,
     run `db-migrate` job (alembic upgrade head) BEFORE rolling out, then deploy services
  3. migrate job: already executed inside step 2; executed here only with --skip-build
  4. scripts/smoke_gcp.sh (needs AGENTCONTROL_API_KEY; skipped with a warning if unset)

Environment:
  FIREBASE_WEB_API_KEY   baked into the dashboard build (NEXT_PUBLIC_FIREBASE_API_KEY)
  AGENTCONTROL_API_KEY   SDK key for the smoke test
USAGE
}

ENV_NAME=""
APPLY=0
PROJECT="${GCP_PROJECT_ID:-}"
REGION="${GCP_REGION:-us-central1}"
REPO="agentcontrol"
SKIP_TF=0 SKIP_BUILD=0 SKIP_SMOKE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) APPLY=0; shift ;;
    --apply) APPLY=1; shift ;;
    --project) PROJECT="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --repo) REPO="$2"; shift 2 ;;
    --skip-terraform) SKIP_TF=1; shift ;;
    --skip-build) SKIP_BUILD=1; shift ;;
    --skip-smoke) SKIP_SMOKE=1; shift ;;
    -h|--help) usage; exit 0 ;;
    -*) echo "unknown option: $1" >&2; usage >&2; exit 2 ;;
    *) [[ -z "$ENV_NAME" ]] || { echo "unexpected argument: $1" >&2; exit 2; }; ENV_NAME="$1"; shift ;;
  esac
done

[[ -n "$ENV_NAME" ]] || { usage >&2; exit 2; }
shopt -s nocasematch
if [[ "$ENV_NAME" == *prod* ]]; then
  echo "Refusing to deploy '$ENV_NAME': production is out of scope for Phase 1." >&2; exit 1
fi
shopt -u nocasematch
case "$ENV_NAME" in dev|staging) ;; *) echo "ENV must be dev or staging (got '$ENV_NAME')" >&2; exit 2 ;; esac

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TF_DIR="$ROOT/infra/terraform/environments/$ENV_NAME"

if [[ -z "$PROJECT" && -f "$TF_DIR/terraform.tfvars" ]]; then
  PROJECT="$(sed -nE 's/^[[:space:]]*project_id[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' "$TF_DIR/terraform.tfvars" | head -n1)"
fi
if [[ -z "$PROJECT" ]]; then
  if [[ $APPLY -eq 1 ]]; then
    echo "No project: pass --project, set GCP_PROJECT_ID, or create $TF_DIR/terraform.tfvars" >&2; exit 2
  fi
  PROJECT="<PROJECT_ID>"
fi

if git -C "$ROOT" rev-parse --verify -q HEAD >/dev/null 2>&1; then
  COMMIT_SHA="$(git -C "$ROOT" rev-parse HEAD)"
  SHORT_SHA="$(git -C "$ROOT" rev-parse --short=7 HEAD)"
  [[ -z "$(git -C "$ROOT" status --porcelain 2>/dev/null)" ]] || echo "WARN: working tree is dirty; image tag $SHORT_SHA will not match the built source exactly" >&2
else
  COMMIT_SHA="manual-$(date -u +%Y%m%d%H%M%S)"
  SHORT_SHA="$COMMIT_SHA"
  echo "WARN: no git HEAD; using tag $COMMIT_SHA" >&2
fi

DEPLOYER_SA="ac-cloudbuild-deployer@${PROJECT}.iam.gserviceaccount.com"
SRC_BUCKET="${PROJECT}-agentcontrol-build-src"

run() {
  printf '+'; printf ' %q' "$@"; printf '\n'
  if [[ $APPLY -eq 1 ]]; then "$@"; fi
}

tf_output() { # tf_output NAME -> value (placeholder in dry-run)
  if [[ $APPLY -eq 1 ]]; then terraform -chdir="$TF_DIR" output -raw "$1"; else echo "<$1>"; fi
}

if [[ $APPLY -eq 1 ]]; then
  for tool in terraform gcloud; do command -v "$tool" >/dev/null || { echo "missing $tool" >&2; exit 2; }; done
  echo "== APPLY mode: env=$ENV_NAME project=$PROJECT region=$REGION tag=$SHORT_SHA"
else
  echo "== DRY RUN (nothing is executed; use --apply): env=$ENV_NAME project=$PROJECT region=$REGION tag=$SHORT_SHA"
fi

# 1. Terraform ---------------------------------------------------------------------
if [[ $SKIP_TF -eq 0 ]]; then
  echo "== [1/4] terraform"
  STATE_BUCKET="${TF_STATE_BUCKET:-${PROJECT}-agentcontrol-tfstate}"
  run terraform -chdir="$TF_DIR" init -input=false -reconfigure \
    -backend-config="bucket=$STATE_BUCKET" -backend-config="prefix=agentcontrol/$ENV_NAME"
  run terraform -chdir="$TF_DIR" plan -input=false -var="project_id=$PROJECT" -var="region=$REGION" -out=tfplan
  run terraform -chdir="$TF_DIR" apply -input=false tfplan
else
  echo "== [1/4] terraform: skipped"
fi

# 2. Cloud Build: build, push, migrate, deploy --------------------------------------
if [[ $SKIP_BUILD -eq 0 ]]; then
  echo "== [2/4] cloud build"
  run gcloud builds submit "$ROOT" \
    --project="$PROJECT" \
    --region="$REGION" \
    --config="$ROOT/infra/cloudbuild/cloudbuild.yaml" \
    --service-account="projects/$PROJECT/serviceAccounts/$DEPLOYER_SA" \
    --gcs-source-staging-dir="gs://$SRC_BUCKET/source" \
    --substitutions="_ENV=$ENV_NAME,_REGION=$REGION,_REPO=$REPO,_PREFIX=${NAME_PREFIX:-agentcontrol},_FIREBASE_API_KEY=${FIREBASE_WEB_API_KEY:-},_FIREBASE_AUTH_DOMAIN=${PROJECT}.firebaseapp.com,COMMIT_SHA=$COMMIT_SHA,SHORT_SHA=$SHORT_SHA"
else
  echo "== [2/4] cloud build: skipped"
fi

# 3. Migrations -------------------------------------------------------------------------
if [[ $SKIP_BUILD -eq 1 ]]; then
  echo "== [3/4] migrate (no build: running job with its current image)"
  run gcloud run jobs execute "${NAME_PREFIX:-agentcontrol}-db-migrate" --project="$PROJECT" --region="$REGION" --wait
else
  echo "== [3/4] migrate: executed by Cloud Build before service rollout (schema first, then code)"
fi

# 4. Smoke ------------------------------------------------------------------------------
if [[ $SKIP_SMOKE -eq 0 ]]; then
  echo "== [4/4] smoke"
  if [[ -z "${AGENTCONTROL_API_KEY:-}" ]]; then
    echo "WARN: AGENTCONTROL_API_KEY not set; skipping smoke. Create an SDK key in the dashboard and run:"
    echo "  API_URL=\$(terraform -chdir=$TF_DIR output -raw control_api_url) AGENTCONTROL_API_KEY=... scripts/smoke_gcp.sh"
  else
    API_URL_VALUE="$(tf_output control_api_url)"
    run env API_URL="$API_URL_VALUE" GCP_PROJECT_ID="$PROJECT" "$ROOT/scripts/smoke_gcp.sh"
  fi
else
  echo "== [4/4] smoke: skipped"
fi

echo "== done"
