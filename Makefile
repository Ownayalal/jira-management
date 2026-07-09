# Short commands for day-to-day work. Run `make` (or `make help`) to see them all.
# Everything uses the project's .venv — no manual "activate" needed.

VENV := .venv
PY   := $(VENV)/bin/python
PIP  := $(VENV)/bin/pip
UVICORN := $(VENV)/bin/uvicorn
HOST ?= 127.0.0.1
PORT ?= 8765

.DEFAULT_GOAL := help

## dev: run the app with auto-reload (restarts on file save) — your everyday command
dev:
	$(UVICORN) app.main:app --host $(HOST) --port $(PORT) --reload

## run: run the app without auto-reload (for normal use)
run:
	$(UVICORN) app.main:app --host $(HOST) --port $(PORT)

## test: run the test suite
test:
	$(PY) -m pytest -q

## install: create the virtualenv (if missing) and install all dependencies
install:
	@test -d $(VENV) || python3 -m venv $(VENV)
	$(PIP) install -r requirements.txt
	$(PIP) install pytest httpx
	@echo "Done. Now: cp .env.example .env  (then add your JIRA_URL + JIRA_TOKEN), then: make dev"

## help: show this list
help:
	@echo "Commands:"
	@grep -E '^## ' $(MAKEFILE_LIST) | sed 's/## /  make /'

.PHONY: dev run test install help
