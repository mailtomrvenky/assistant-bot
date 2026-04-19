#!/usr/bin/env bash
# scripts/server-setup.sh
# Run once on the server after cloning the repo.
# Usage: bash scripts/server-setup.sh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SERVICE_NAME="assistant-bot"
SERVICE_USER="$(whoami)"
SERVICE_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
info()  { echo -e "${GREEN}[setup]${NC} $*"; }
warn()  { echo -e "${YELLOW}[setup]${NC} $*"; }
error() { echo -e "${RED}[setup]${NC} $*" >&2; exit 1; }

cd "$PROJECT_DIR"

# ── 1. Prerequisites ──────────────────────────────────────────────────────────
info "Checking prerequisites..."

command -v python3 >/dev/null || error "python3 not found. Install with: sudo apt install python3 python3-venv"
command -v git     >/dev/null || error "git not found. Install with: sudo apt install git"

PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
REQUIRED="3.10"
if python3 -c "import sys; exit(0 if sys.version_info >= (3,10) else 1)"; then
    info "Python $PYTHON_VERSION OK"
else
    error "Python $REQUIRED+ required (found $PYTHON_VERSION). Upgrade with: sudo apt install python3.11"
fi

# ── 2. .env must exist ────────────────────────────────────────────────────────
if [ ! -f ".env" ]; then
    warn ".env not found — copying .env.example as a starting point."
    cp .env.example .env
    warn "Edit .env now and fill in your real tokens before starting the bot:"
    warn "  nano ${PROJECT_DIR}/.env"
    warn "Then re-run this script or run: sudo systemctl start ${SERVICE_NAME}"
fi

# ── 3. Virtual environment ────────────────────────────────────────────────────
info "Setting up virtual environment..."
if [ ! -d ".venv" ]; then
    python3 -m venv .venv
fi
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt
info "Dependencies installed."

# ── 4. GitHub SSH deploy key ──────────────────────────────────────────────────
DEPLOY_KEY="$HOME/.ssh/id_ed25519_assistant_bot_deploy"
if [ ! -f "$DEPLOY_KEY" ]; then
    info "Generating a GitHub deploy key for this server..."
    ssh-keygen -t ed25519 -C "assistant-bot-server-deploy" -f "$DEPLOY_KEY" -N ""
    echo ""
    warn "═══════════════════════════════════════════════════════════"
    warn "Add this deploy key to GitHub (read-only is enough):"
    warn "https://github.com/mailtomrvenky/assistant-bot/settings/keys/new"
    warn ""
    cat "${DEPLOY_KEY}.pub"
    warn "═══════════════════════════════════════════════════════════"
    echo ""
    # Configure SSH to use this key for GitHub pulls
    SSH_CONFIG="$HOME/.ssh/config"
    if ! grep -q "Host github-assistant-bot" "$SSH_CONFIG" 2>/dev/null; then
        cat >> "$SSH_CONFIG" <<EOF

Host github-assistant-bot
  HostName github.com
  User git
  IdentityFile ${DEPLOY_KEY}
  IdentitiesOnly yes
EOF
    fi
    # Update repo remote to use the deploy key host alias
    git remote set-url origin git@github-assistant-bot:mailtomrvenky/assistant-bot.git
    warn "Add the deploy key to GitHub, then press Enter to continue..."
    read -r
else
    info "Deploy key already exists — skipping."
fi

# ── 5. Systemd service ────────────────────────────────────────────────────────
info "Installing systemd service: ${SERVICE_NAME}..."

sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=Smart Tasks Telegram Bot
Documentation=https://github.com/mailtomrvenky/assistant-bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${SERVICE_USER}
WorkingDirectory=${PROJECT_DIR}
EnvironmentFile=${PROJECT_DIR}/.env
ExecStart=${PROJECT_DIR}/.venv/bin/python bot.py
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal
SyslogIdentifier=${SERVICE_NAME}

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable "$SERVICE_NAME"

info "Systemd service installed and enabled."

# ── 6. Start the service ──────────────────────────────────────────────────────
if [ -f ".env" ] && ! grep -qE "^TELEGRAM_BOT_TOKEN=your_" .env; then
    info "Starting ${SERVICE_NAME}..."
    sudo systemctl restart "$SERVICE_NAME"
    sleep 2
    sudo systemctl status "$SERVICE_NAME" --no-pager -l
else
    warn ".env still has placeholder values — fill it in, then run:"
    warn "  sudo systemctl start ${SERVICE_NAME}"
fi

echo ""
info "Setup complete! Useful commands:"
echo "  sudo systemctl status ${SERVICE_NAME}   — check status"
echo "  sudo journalctl -u ${SERVICE_NAME} -f   — follow logs"
echo "  sudo systemctl restart ${SERVICE_NAME}  — restart"
echo "  sudo systemctl stop ${SERVICE_NAME}     — stop"
