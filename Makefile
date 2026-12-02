# MindGuard developer commands. Run `make help`.
PY      := backend/.venv/bin/python
PYTHON  ?= python3.13
PORT    ?= 8000

.PHONY: help setup models doctor dev backend frontend test e2e build docker calibrate clean

help:
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-11s %s\n", $$1, $$2}'

setup: backend/.venv frontend/node_modules e2e/node_modules ## Install backend, frontend and e2e dependencies

backend/.venv: backend/requirements.txt backend/requirements-dev.txt
	$(PYTHON) -m venv backend/.venv
	backend/.venv/bin/pip install -q --upgrade pip
	backend/.venv/bin/pip install -q -r backend/requirements-dev.txt
	@touch backend/.venv

frontend/node_modules: frontend/package.json
	cd frontend && npm install --no-audit --no-fund
	@touch frontend/node_modules

e2e/node_modules: e2e/package.json
	cd e2e && npm install --no-audit --no-fund && npx playwright install chromium
	@touch e2e/node_modules

models: backend/.venv ## Download the emotion, crisis, MiniLM, whisper and speech models into backend/app/models
	$(PY) backend/scripts/fetch_models.py

doctor: ## Check the local setup: models present, tools signed in (run this first if results look odd)
	$(PY) backend/scripts/doctor.py

backend: backend/.venv ## Run the API with demo routes on :8000 (development only)
	cd backend && MINDGUARD_DEMO_MODE=1 .venv/bin/uvicorn app.main:app --reload --port $(PORT)

frontend: frontend/node_modules ## Run the Vite dev server (proxies /api to :8000)
	cd frontend && npm run dev

dev: ## Run backend and frontend together (Ctrl-C stops both)
	@trap 'kill 0' INT TERM; $(MAKE) -s backend & $(MAKE) -s frontend & wait

test: backend/.venv frontend/node_modules ## Backend unit and API tests, and frontend unit tests
	cd backend && .venv/bin/pytest
	cd frontend && npm test --silent

build: frontend/node_modules ## Production build of the frontend into frontend/dist
	cd frontend && npm run build

e2e: build e2e/node_modules ## Acceptance tests (AC1-AC10) against the production build
	cd e2e && npx playwright test

calibrate: backend/.venv ## Re-run crisis calibration and print the report (add WRITE=1 to update thresholds)
	$(PY) ml/calibrate_crisis.py $(if $(WRITE),--write,)

docker: models build ## Build the production Docker image
	docker build -t mindguard .

clean:
	rm -rf frontend/dist e2e/test-results e2e/playwright-report backend/.pytest_cache
