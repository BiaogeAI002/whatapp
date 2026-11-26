#!/usr/bin/env bash
# D11 picker real-backend integration runbook (one command).
#
#   bash vue/admin/media-picker-harness/run-real.sh
#
# Takes the shared serial lock, creates a uniquely suffixed throwaway database,
# runs alembic + the seed script, starts uvicorn, runs the real-mode browser
# harness, then ALWAYS drops the database and stops the service (trap), printing
# db_remaining. Nothing here starts the outbound worker or touches a provider.
#
# Env knobs (all optional):
#   DB_NAME         default wa_picker_e2e_<epoch>_test
#   SERVICE_PORT    default 8100
#   EVIDENCE_DIR    default ~/.dsh/bot/workspace/evidence/picker-real-e2e
#   SECRET_KEY      default picker-e2e-signing-secret (development only)
#   SEED_PASSWORD   default correct-password-123
#   LOCK_FILE       default /var/tmp/wa-qa-d10-serial.lock

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
SERVICE_DIR="$REPO_ROOT/Service"
ADMIN_DIR="$REPO_ROOT/vue/admin"

DB_NAME="${DB_NAME:-wa_picker_e2e_$(date +%s)_test}"
SERVICE_PORT="${SERVICE_PORT:-8100}"
EVIDENCE_DIR="${EVIDENCE_DIR:-$HOME/.dsh/bot/workspace/evidence/picker-real-e2e}"
SECRET_KEY="${SECRET_KEY:-picker-e2e-signing-secret}"
SEED_PASSWORD="${SEED_PASSWORD:-correct-password-123}"
LOCK_FILE="${LOCK_FILE:-/var/tmp/wa-qa-d10-serial.lock}"

mkdir -p "$EVIDENCE_DIR"
SUMMARY="$EVIDENCE_DIR/summary.txt"
: >"$SUMMARY"

log() {
  printf '%s\n' "$*" | tee -a "$SUMMARY"
}

# --- serial window -----------------------------------------------------------
exec 9>>"$LOCK_FILE"
if ! flock -n -E 75 9; then
  echo "LOCK_BUSY_exit75 (another test window is active: $LOCK_FILE)"
  exit 75
fi
log "lock_acquired=yes"
log "lock_file=$LOCK_FILE"

# --- preflight (no database touched yet) -------------------------------------
if [ ! -x "$SERVICE_DIR/.venv/bin/python" ]; then
  echo "Service/.venv missing; run: cd Service && uv sync --locked" >&2
  exit 1
fi
if ! docker exec infra-mysql-1 mysqladmin -uroot -proot ping >/dev/null 2>&1; then
  echo "infra-mysql-1 not reachable" >&2
  exit 1
fi
if pgrep -fa "pytest|vitest" >/dev/null 2>&1; then
  echo "another pytest/vitest is running despite the lock; refusing to start" >&2
  pgrep -fa "pytest|vitest" >&2 || true
  exit 76
fi
if command -v ss >/dev/null 2>&1 && ss -ltn | grep -q ":$SERVICE_PORT "; then
  echo "port $SERVICE_PORT already in use" >&2
  exit 1
fi
log "worktree_head=$(git -C "$REPO_ROOT" rev-parse HEAD)"
log "worktree_dirty_lines=$(git -C "$REPO_ROOT" status --porcelain | wc -l)"
log "db=$DB_NAME"
log "service_port=$SERVICE_PORT"

# --- always clean up ---------------------------------------------------------
UVICORN_PID=""
cleanup() {
  local rc=$?
  trap - EXIT
  if [ -n "$UVICORN_PID" ]; then
    kill "$UVICORN_PID" 2>/dev/null || true
    wait "$UVICORN_PID" 2>/dev/null || true
    log "uvicorn_stopped=yes"
  fi
  docker exec infra-mysql-1 mysql -uroot -proot \
    -e "DROP DATABASE IF EXISTS \`$DB_NAME\`" >/dev/null 2>&1 || true
  local remaining
  remaining="$(docker exec infra-mysql-1 mysql -uroot -proot -N -e \
    "SELECT COUNT(*) FROM information_schema.schemata WHERE schema_name='$DB_NAME'" \
    2>/dev/null || echo unknown)"
  log "db_remaining=$remaining"
  log "exit_code=$rc"
  exit "$rc"
}
trap cleanup EXIT

# --- database, migrations, seed ---------------------------------------------
docker exec infra-mysql-1 mysql -uroot -proot \
  -e "CREATE DATABASE \`$DB_NAME\` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci"
log "db_created=yes"
export DATABASE_URL="mysql+pymysql://root:root@127.0.0.1:3306/$DB_NAME"

(cd "$SERVICE_DIR" && .venv/bin/alembic upgrade head) \
  >"$EVIDENCE_DIR/alembic.log" 2>&1
log "alembic_exit=0"

(cd "$SERVICE_DIR" && DATABASE_URL="$DATABASE_URL" PYTHONPATH="$SERVICE_DIR" \
  .venv/bin/python "$SCRIPT_DIR/seed_media_picker.py") \
  | tee "$EVIDENCE_DIR/seed.json" >/dev/null
log "seed_exit=0"

read -r TENANT USERNAME PASSWORD < <(python3 - "$EVIDENCE_DIR/seed.json" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
print(data["tenant_code"], data["username"], data["password"])
PY
)
log "tenant_code=$TENANT"

# --- service ----------------------------------------------------------------
(cd "$SERVICE_DIR" && \
  DATABASE_URL="$DATABASE_URL" \
  APP_ENV=development \
  SECRET_KEY="$SECRET_KEY" \
  exec .venv/bin/uvicorn app.main:create_app --factory \
    --host 127.0.0.1 --port "$SERVICE_PORT") \
  >"$EVIDENCE_DIR/uvicorn.log" 2>&1 &
UVICORN_PID=$!

ready=no
for _ in $(seq 1 120); do
  if curl -fsS "http://127.0.0.1:$SERVICE_PORT/health" >/dev/null 2>&1; then
    ready=yes
    break
  fi
  if ! kill -0 "$UVICORN_PID" 2>/dev/null; then
    break
  fi
  sleep 0.5
done
if [ "$ready" != yes ]; then
  log "service_ready=no"
  tail -40 "$EVIDENCE_DIR/uvicorn.log" >&2 || true
  exit 1
fi
log "service_ready=yes"

# --- real-mode browser run ---------------------------------------------------
set +e
(
  cd "$ADMIN_DIR" && \
  HARNESS_REAL=1 \
  HARNESS_TENANT_CODE="$TENANT" \
  HARNESS_USER="$USERNAME" \
  HARNESS_PASSWORD="$PASSWORD" \
  HARNESS_OUT="$EVIDENCE_DIR/result.json" \
  node media-picker-harness/run.mjs
) 2>&1 | tee "$EVIDENCE_DIR/harness.log"
HARNESS_EXIT=${PIPESTATUS[0]}
set -e
log "harness_exit=$HARNESS_EXIT"
log "result_file=$EVIDENCE_DIR/result.json"
exit "$HARNESS_EXIT"
