#!/usr/bin/env bash
# start.sh — bootstrap the venv and run the bot
set -euo pipefail

# Always run from the project root, regardless of where you call this from
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

# ── Colours ───────────────────────────────────────────────────────────────────
GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'

info()  { echo -e "${GREEN}[bot]${NC} $*"; }
warn()  { echo -e "${YELLOW}[bot]${NC} $*"; }
error() { echo -e "${RED}[bot]${NC} $*" >&2; }

# ── Guard: .env must exist ────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    error ".env file not found."
    error "Copy .env.example to .env and fill in your tokens, then re-run."
    exit 1
fi

# ── Create venv if missing ────────────────────────────────────────────────────
if [ ! -d ".venv" ]; then
    info "No virtual environment found — creating .venv ..."
    python3 -m venv .venv
fi

PYTHON=".venv/bin/python"
PIP=".venv/bin/pip"

# ── Install / sync dependencies ───────────────────────────────────────────────
info "Checking dependencies ..."
"$PIP" install --quiet --require-virtualenv -r requirements.txt

# ── Validate required env vars before starting ────────────────────────────────
check_var() {
    # Read the value from .env (ignore comments and blank lines)
    local val
    val=$(grep -E "^${1}=" .env | cut -d= -f2- | tr -d '"' | tr -d "'")
    if [ -z "$val" ]; then
        error "Required variable ${1} is not set in .env"
        exit 1
    fi
}

check_var TELEGRAM_BOT_TOKEN
check_var ANTHROPIC_API_KEY

# ── Launch ────────────────────────────────────────────────────────────────────
info "Starting bot  (Ctrl-C to stop)"
echo ""
# exec replaces the shell process so Ctrl-C / kill go straight to Python
exec "$PYTHON" bot.py
