#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$0")/.."
root=$PWD
# shellcheck source=scripts/compose-ownership.sh
source scripts/compose-ownership.sh

compose() {
  docker_local compose --project-directory "$root" --env-file "$state/env" \
    -p "$project" -f "$root/compose.yaml" -f "$root/compose.ci.yaml" "$@"
}

load_state() {
  state=$1
  [[ -d "$state" && -O "$state" && -f "$state/identity" && -f "$state/env" ]] || return 1
  {
    read -r project
    read -r owner
    read -r engine_context
    read -r engine_id
  } < "$state/identity"
  [[ "$project" =~ ^modora-ci-[a-z0-9-]+$ && "$owner" =~ ^[a-f0-9]+$ ]] || return 1
  [[ $(docker_local info --format '{{.ID}}') == "$engine_id" ]] || return 1
}

cleanup() {
  check_project_owner || return 1
  compose down --volumes --remove-orphans --timeout 15 >/dev/null 2>&1 || {
    echo "Cleanup failed. Retry with bash scripts/verify-backend.sh --cleanup $state" >&2
    return 1
  }
  rm -rf -- "$state"
}

if [[ ${1:-} == --cleanup ]]; then
  [[ $# == 2 ]] || exit 2
  load_state "$2" || { echo "Invalid cleanup ownership state." >&2; exit 1; }
  cleanup
  exit
fi
[[ $# == 0 ]] || { echo "Usage: $0 [--cleanup STATE]" >&2; exit 2; }
select_local_engine
umask 077
state=$(mktemp -d "${TMPDIR:-/tmp}/modora-ci.XXXXXXXX")
owner=$(openssl rand -hex 16)
project="modora-ci-$owner"
printf '%s\n' "$project" "$owner" "$engine_context" "$engine_id" > "$state/identity"
{
  printf 'DJANGO_SECRET_KEY=%s\n' "$(openssl rand -hex 32)"
  printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)"
  printf 'POSTGRES_DB=modora_ci\nPOSTGRES_USER=modora_ci\nMODORA_OWNER=%s\n' "$owner"
} > "$state/env"
if [[ -n ${GITHUB_ENV:-} ]]; then
  printf 'MODORA_CI_STATE=%s\n' "$state" >> "$GITHUB_ENV"
fi
allocated=0
step=preflight
finish() {
  local result=$?
  trap - EXIT ERR INT TERM
  if (( result != 0 )); then echo "Backend verification failed at $step (exit $result)." >&2; fi
  if (( allocated )); then
    if ! cleanup; then result=1; fi
  else
    rm -rf -- "$state"
  fi
  exit "$result"
}
trap finish EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_step() {
  step=$1
  shift
  echo "Backend step: $step"
  "$@"
}
check_project_owner
compose config --format json | python3 scripts/check-compose-config.py "$project" "$owner"
allocated=1
run_step build compose build web verify
run_step services compose up -d --wait --wait-timeout 120 postgres redis
run_step database-readiness compose run --rm --no-deps verify python -c \
  'import os, psycopg; psycopg.connect(host="postgres", dbname=os.environ["POSTGRES_DB"], user=os.environ["POSTGRES_USER"], password=os.environ["POSTGRES_PASSWORD"], connect_timeout=3).close()'
run_step ruff-check compose run --rm --no-deps verify ruff check --no-cache .
run_step ruff-format compose run --rm --no-deps verify ruff format --no-cache --check .
run_step staging-contract-tests compose run --rm --no-deps verify python -m pytest -p no:cacheprovider tests/test_staging_contract.py
run_step openapi-contract-tests compose run --rm --no-deps verify python -m pytest -p no:cacheprovider tests/test_openapi_contract.py
run_step model-drift compose run --rm --no-deps verify python manage.py makemigrations --check --dry-run --settings=tests.integration_settings
run_step migrate compose run --rm --no-deps verify python manage.py migrate --noinput
run_step migration-check compose run --rm --no-deps verify python manage.py migrate --check
run_step phase-exit-discovery compose run --rm --no-deps verify env DJANGO_SETTINGS_MODULE=tests.integration_settings python -c \
  'import django, unittest; django.setup(); loader = unittest.TestLoader(); names = ("apps.orders.tests.test_p11_exit_check.P11ExitCheckTests", "apps.legal.tests.test_p12_exit_check.LegalP12ExitCheckTests"); suites = [loader.loadTestsFromName(name) for name in names]; assert all(suite.countTestCases() > 0 for suite in suites) and not loader.errors, loader.errors'
run_step database-tests compose run --rm --no-deps verify python manage.py test tests.test_database_baseline tests.test_migration_upgrade apps.identity.tests apps.workspaces.tests apps.integrations.tests apps.catalog.tests apps.customers.tests apps.booking.tests apps.crm.tests apps.billing.tests apps.payments.tests apps.orders.tests apps.legal.tests --settings=tests.integration_settings --noinput
run_step phase-policy-tests compose run --rm --no-deps verify python -m pytest -p no:cacheprovider apps/booking/tests/test_free_busy_policy.py apps/booking/tests/test_org_coordination_policy.py apps/catalog/tests/test_department_provider_policy.py apps/crm/tests/test_follow_up_time.py apps/payments/tests/test_domain_gateway.py
run_step plan-access-tests compose run --rm --no-deps verify python -m pytest -p no:cacheprovider apps/workspaces/tests/test_plan_access.py --ds=tests.integration_settings
run_step runtime compose up -d --wait --wait-timeout 180 web beat
run_step health compose exec -T web python -c \
  "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=5).close()"
run_step worker compose exec -T web python -m modora.runtime_smoke
echo "Backend verification passed."
