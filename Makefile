# CommissionLens developer tasks. `make test` is the CI-style run.
PY      ?= python3.12
VENV    ?= .venv
PYBIN   := $(VENV)/bin/python

.PHONY: help install test test-backend test-frontend test-e2e up down logs dev-api dev-ui clean

help:
	@echo "make install       create .venv and install frontend deps"
	@echo "make test          backend tests + frontend typecheck/build + Playwright smoke test"
	@echo "make up / down     docker compose up --build / down"
	@echo "make dev-api       API with embedded simulator on :8000 (no Docker)"
	@echo "make dev-ui        Next.js dev server on :3000"

install: $(VENV)/.installed frontend/node_modules/.installed

$(VENV)/.installed: backend/pyproject.toml
	$(PY) -m venv $(VENV)
	$(PYBIN) -m pip install -q --upgrade pip
	$(PYBIN) -m pip install -q -e 'backend[dev]'
	touch $@

frontend/node_modules/.installed: frontend/package-lock.json
	cd frontend && npm ci --no-audit --no-fund
	touch $@

test: test-backend test-frontend test-e2e

test-backend: $(VENV)/.installed
	$(PYBIN) -m pytest -q backend

test-frontend: frontend/node_modules/.installed
	cd frontend && npx tsc --noEmit && npm run build

# Starts its own API (embedded simulator) on :8000 and UI on :3000, so stop
# `docker compose` first. Needs a Chromium for Playwright: `cd frontend && npx playwright install chromium`.
test-e2e: install
	cd frontend && CI=1 CL_PYTHON=../$(PYBIN) npx playwright test

up:
	docker compose up --build

down:
	docker compose down

logs:
	docker compose logs -f

dev-api: $(VENV)/.installed
	$(PYBIN) -m commissionlens.api --embed-sim --host 127.0.0.1

dev-ui: frontend/node_modules/.installed
	cd frontend && npm run dev

clean:
	rm -rf $(VENV) frontend/node_modules frontend/.next frontend/test-results
