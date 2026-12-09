#!/usr/bin/env bash
set -Eeuo pipefail

version=${1:-}
ghcr_username=${2:-}
backend_image=${3:-}
frontend_image=${4:-}
deploy_path=${5:-}
app_url=${6:-}
api_health_url=${7:-}
candidate_compose=${8:-}
candidate_caddy=${9:-}

if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "Version không hợp lệ: $version" >&2
  exit 1
fi
for value in "$ghcr_username" "$backend_image" "$frontend_image" \
  "$deploy_path" "$app_url" "$api_health_url" "$candidate_compose" "$candidate_caddy"; do
  if [ -z "$value" ]; then
    echo "Thiếu tham số deploy bắt buộc." >&2
    exit 1
  fi
done

emit_result() {
  printf 'P240_RESULT %s=%s\n' "$1" "$2"
}

env_file="$deploy_path/.env.production"
compose_file="$deploy_path/compose.prod.yml"
caddy_file="$deploy_path/deploy/Caddyfile"
if [ ! -f "$env_file" ] || [ ! -f "$compose_file" ]; then
  echo "Thiếu .env.production hoặc compose.prod.yml trong $deploy_path." >&2
  exit 1
fi
if [ ! -f "$candidate_compose" ] || [ ! -f "$candidate_caddy" ]; then
  echo "Thiếu compose.prod.yml hoặc Caddyfile của release candidate." >&2
  exit 1
fi

env_value() {
  local name=$1
  local count
  count=$(grep -c "^${name}=" "$env_file" || true)
  if [ "$count" -ne 1 ]; then
    return 1
  fi
  sed -n "s/^${name}=//p" "$env_file"
}

require_secret() {
  local name=$1
  local value
  if ! value=$(env_value "$name") || [ -z "$value" ] || [[ "$value" == replace-with-* ]]; then
    echo ".env.production phải có đúng một $name và giá trị không được để trống." >&2
    return 1
  fi
}

require_value() {
  local name=$1
  local expected=$2
  local actual
  if ! actual=$(env_value "$name") || [ "$actual" != "$expected" ]; then
    echo ".env.production yêu cầu $name=$expected cho release v2." >&2
    return 1
  fi
}

tag_count=$(grep -c '^IMAGE_TAG=' "$env_file" || true)
if [ "$tag_count" -ne 1 ]; then
  echo ".env.production phải có đúng một dòng IMAGE_TAG=." >&2
  exit 1
fi
previous_version=$(env_value IMAGE_TAG)
if [[ ! "$previous_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  echo "IMAGE_TAG hiện tại không phải SemVer hợp lệ." >&2
  exit 1
fi
emit_result previous_version "$previous_version"

major_version=${version%%.*}
if [ "$major_version" -ge 2 ]; then
  for key in MISTRAL_API_KEY OPENAI_API_KEY GEMINI_API_KEY; do
    require_secret "$key"
  done
  require_value MISTRAL_MODEL mistral-small-2603
  require_value OPENAI_MODEL gpt-5.6-terra
  require_value GEMINI_MODEL gemini-2.5-flash
fi

docker_config=$(mktemp -d)
export DOCKER_CONFIG="$docker_config"
original_compose=""
original_caddy=""
infra_installed=false
infra_committed=false
tag_changed=false

set_image_tag() {
  local new_tag=$1
  local env_tmp
  env_tmp=$(mktemp "$deploy_path/.env.production.XXXXXX")
  if ! awk -v tag="$new_tag" '
    BEGIN { updated = 0 }
    /^IMAGE_TAG=/ { print "IMAGE_TAG=" tag; updated++; next }
    { print }
    END { if (updated != 1) exit 42 }
  ' "$env_file" > "$env_tmp"; then
    rm -f -- "$env_tmp"
    return 1
  fi
  chmod --reference="$env_file" "$env_tmp"
  mv -f -- "$env_tmp" "$env_file"
}

restore_infrastructure() {
  if [ -n "$original_compose" ] && [ -f "$original_compose" ]; then
    cp -p -- "$original_compose" "$compose_file"
  fi
  if [ -n "$original_caddy" ] && [ -f "$original_caddy" ]; then
    mkdir -p -- "$(dirname "$caddy_file")"
    cp -p -- "$original_caddy" "$caddy_file"
  fi
  infra_installed=false
}

cleanup() {
  if [ "$infra_committed" != true ]; then
    if [ "$tag_changed" = true ]; then
      set_image_tag "$previous_version" >/dev/null 2>&1 || true
    fi
    if [ "$infra_installed" = true ]; then
      restore_infrastructure >/dev/null 2>&1 || true
    fi
  fi
  docker logout ghcr.io >/dev/null 2>&1 || true
  rm -rf -- "$docker_config"
  [ -z "$original_compose" ] || rm -f -- "$original_compose"
  [ -z "$original_caddy" ] || rm -f -- "$original_caddy"
}
trap cleanup EXIT

IFS= read -r ghcr_token
if [ -z "$ghcr_token" ]; then
  echo "Không nhận được token đọc GHCR." >&2
  exit 1
fi
printf '%s' "$ghcr_token" | docker login ghcr.io --username "$ghcr_username" --password-stdin
unset ghcr_token

cd "$deploy_path"
compose=(docker compose --env-file "$env_file" -f "$compose_file")
container_health=not-run
app_health=not-run
api_health=not-run
database_health=not-run
database_backup=not-run
rollback_health=not-required

emit_health_results() {
  emit_result container_health "$container_health"
  emit_result app_health "$app_health"
  emit_result api_health "$api_health"
  emit_result database_health "$database_health"
  emit_result database_backup "$database_backup"
  emit_result rollback_health "$rollback_health"
}

backup_database() {
  local backup_dir backup_path database_cid
  database_cid=$("${compose[@]}" ps -q database)
  if [ -z "$database_cid" ]; then
    echo "Không tìm thấy PostgreSQL đang chạy để backup trước migration." >&2
    database_backup=failed
    return 1
  fi
  backup_dir="$deploy_path/backups"
  mkdir -p -- "$backup_dir"
  backup_path="$backup_dir/p240-before-${version}-$(date -u +%Y%m%dT%H%M%SZ).dump"
  umask 077
  if ! "${compose[@]}" exec -T database sh -c \
    'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --format=custom' \
    > "$backup_path"; then
    rm -f -- "$backup_path"
    database_backup=failed
    return 1
  fi
  if [ ! -s "$backup_path" ]; then
    rm -f -- "$backup_path"
    database_backup=failed
    return 1
  fi
  database_backup=$(basename "$backup_path")
}

install_candidate_infrastructure() {
  original_compose=$(mktemp "$deploy_path/.compose.prod.yml.XXXXXX")
  cp -p -- "$compose_file" "$original_compose"
  original_caddy=$(mktemp "$deploy_path/.Caddyfile.XXXXXX")
  if [ -f "$caddy_file" ]; then
    cp -p -- "$caddy_file" "$original_caddy"
  else
    : > "$original_caddy"
  fi
  mkdir -p -- "$(dirname "$caddy_file")"
  install -m 644 -- "$candidate_compose" "$compose_file"
  install -m 644 -- "$candidate_caddy" "$caddy_file"
  infra_installed=true
  compose=(docker compose --env-file "$env_file" -f "$compose_file")
  "${compose[@]}" config --quiet
}

upgrade_and_seed_database() {
  if [ "$major_version" -lt 2 ]; then
    database_health=not-required
    return 0
  fi
  database_health=failed
  "${compose[@]}" run --rm --no-deps backend alembic upgrade head || return 1
  "${compose[@]}" run --rm --no-deps -e ENABLE_DEMO_FIXTURES=true \
    backend python -m src.services.db --seed || return 1
  "${compose[@]}" run --rm --no-deps backend python -m scripts.verify_production_db || return 1
  database_health=healthy
}

check_containers() {
  local service cid state health
  container_health=healthy
  for service in database backend frontend caddy; do
    cid=$("${compose[@]}" ps -q "$service")
    if [ -z "$cid" ]; then
      echo "Không tìm thấy container cho service $service." >&2
      container_health=failed
      return 1
    fi
    state=$(docker inspect --format '{{.State.Status}}' "$cid")
    health=$(docker inspect \
      --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
      "$cid")
    if [ "$state" != running ] || { [ "$health" != none ] && [ "$health" != healthy ]; }; then
      echo "Service $service không healthy (state=$state, health=$health)." >&2
      container_health=failed
      return 1
    fi
  done
}

check_endpoints() {
  local api_body
  app_health=failed
  api_health=failed
  curl --fail --silent --show-error --location --max-time 20 \
    --retry 5 --retry-delay 2 --retry-all-errors "$app_url" >/dev/null || return 1
  app_health=healthy
  api_body=$(curl --fail --silent --show-error --location --max-time 20 \
    --retry 5 --retry-delay 2 --retry-all-errors "$api_health_url") || return 1
  if ! grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"' <<< "$api_body"; then
    echo "API health endpoint không trả status=ok." >&2
    return 1
  fi
  api_health=healthy
}

start_and_verify() {
  "${compose[@]}" config --quiet || return 1
  "${compose[@]}" up -d --wait --wait-timeout 300 || return 1
  check_containers || return 1
  check_endpoints || return 1
}

echo "Pull candidate images trước khi đổi IMAGE_TAG."
if ! docker pull "$backend_image:$version" || \
  ! docker pull "$frontend_image:$version" || \
  ! docker image inspect "$backend_image:$version" >/dev/null || \
  ! docker image inspect "$frontend_image:$version" >/dev/null; then
  emit_result deployment_health candidate-pull-failed
  emit_health_results
  exit 1
fi

if ! backup_database; then
  emit_result deployment_health database-backup-failed
  emit_health_results
  exit 1
fi
if ! install_candidate_infrastructure; then
  emit_result deployment_health infrastructure-update-failed
  emit_health_results
  exit 1
fi
if ! set_image_tag "$version"; then
  emit_result deployment_health config-update-failed
  emit_health_results
  exit 1
fi
tag_changed=true

if upgrade_and_seed_database && start_and_verify; then
  infra_committed=true
  emit_result deployment_health healthy
  emit_health_results
  exit 0
fi

echo "Deploy $version thất bại; phục hồi IMAGE_TAG=$previous_version và hạ tầng trước release." >&2
emit_result deployment_health failed
set_image_tag "$previous_version" || true
tag_changed=false
restore_infrastructure || true
compose=(docker compose --env-file "$env_file" -f "$compose_file")

if start_and_verify; then
  rollback_health=healthy
  infra_committed=true
  echo "Rollback về $previous_version thành công." >&2
else
  rollback_health=failed
  echo "Rollback về $previous_version thất bại; cần can thiệp thủ công." >&2
fi
emit_health_results
exit 1
