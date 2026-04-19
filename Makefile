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
