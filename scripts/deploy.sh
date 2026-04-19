#!/usr/bin/env bash
# scripts/deploy.sh
# Run on the SERVER — called automatically by `make deploy` via SSH.
# Can also be run manually: bash scripts/deploy.sh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="assistant-bot"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
info()  { echo -e "${GREEN}[deploy]${NC} $*"; }
warn()  { echo -e "${YELLOW}[deploy]${NC} $*"; }
error() { echo -e "${RED}[deploy]${NC} $*" >&2; exit 1; }

cd "$PROJECT_DIR"

# ── Pull latest code ──────────────────────────────────────────────────────────
info "Pulling latest code from GitHub..."
git pull origin main

# ── Sync dependencies (no-op if requirements.txt unchanged) ──────────────────
info "Syncing dependencies..."
.venv/bin/pip install --quiet -r requirements.txt

# ── Run migrations (safe: only applies new ones) ─────────────────────────────
info "Running database migrations..."
.venv/bin/python - <<'PYEOF'
import asyncio, database
asyncio.run(database.init_db())
print("  Migrations OK")
PYEOF

# ── Restart service ───────────────────────────────────────────────────────────
info "Restarting ${SERVICE_NAME}..."
sudo systemctl restart "$SERVICE_NAME"
sleep 2

# ── Verify ───────────────────────────────────────────────────────────────────
if sudo systemctl is-active --quiet "$SERVICE_NAME"; then
    info "Bot is running ✓"
    sudo systemctl status "$SERVICE_NAME" --no-pager -l | tail -8
else
    error "Service failed to start. Check logs: sudo journalctl -u ${SERVICE_NAME} -n 50"
fi
