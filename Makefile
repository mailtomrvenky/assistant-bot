.DEFAULT_GOAL := help
PYTHON := .venv/bin/python
PIP    := .venv/bin/pip
PYTEST := .venv/bin/pytest

# ── Setup ─────────────────────────────────────────────────────────────────────

.venv:
	python3 -m venv .venv

.PHONY: install
install: .venv  ## Install production dependencies
	$(PIP) install --quiet -r requirements.txt

.PHONY: install-dev
install-dev: .venv  ## Install dev + test dependencies
	$(PIP) install --quiet -r requirements-dev.txt

.PHONY: update
update: .venv  ## Upgrade all dependencies to latest compatible versions
	$(PIP) install --quiet --upgrade -r requirements.txt

# ── Run ───────────────────────────────────────────────────────────────────────

.PHONY: start
start:  ## Start the bot (bootstraps venv automatically)
	@bash start.sh

# ── Deploy ────────────────────────────────────────────────────────────────────

# Usage: make deploy SERVER=192.168.1.x
#        make deploy SERVER=venky@192.168.1.x
SERVER ?=

.PHONY: deploy
deploy:  ## Push to GitHub then deploy to server  (SERVER=<ip>)
	@if [ -z "$(SERVER)" ]; then \
	  echo "Usage: make deploy SERVER=<ip-or-user@ip>"; exit 1; fi
	@echo "Pushing to GitHub..."
	git push origin main
	@echo "Deploying to $(SERVER)..."
	ssh $(SERVER) 'cd ~/assistant-bot && bash scripts/deploy.sh'

.PHONY: deploy-status
deploy-status:  ## Show bot service status on server  (SERVER=<ip>)
	@if [ -z "$(SERVER)" ]; then \
	  echo "Usage: make deploy-status SERVER=<ip-or-user@ip>"; exit 1; fi
	ssh $(SERVER) 'sudo systemctl status assistant-bot --no-pager -l'

.PHONY: logs
logs:  ## Tail live bot logs from server  (SERVER=<ip>)
	@if [ -z "$(SERVER)" ]; then \
	  echo "Usage: make logs SERVER=<ip-or-user@ip>"; exit 1; fi
	ssh $(SERVER) 'sudo journalctl -u assistant-bot -f'

# ── Test ──────────────────────────────────────────────────────────────────────

.PHONY: test
test: install-dev  ## Run all tests
	$(PYTEST) -v

.PHONY: test-cov
test-cov: install-dev  ## Run tests with coverage report
	$(PYTEST) -v --cov=. --cov-omit=".venv/*,tests/*" --cov-report=term-missing

.PHONY: test-fast
test-fast:  ## Run tests (skip dependency check — assumes venv is ready)
	$(PYTEST) -v

# ── Help ──────────────────────────────────────────────────────────────────────

.PHONY: help
help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'
