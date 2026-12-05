.PHONY: bootstrap dev stop lint format typecheck test test-dsp test-integration test-e2e test-security validate build

PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip

bootstrap:
	python3 -m venv .venv
	$(PIP) install -e ".[dev]"
	cd sleepscape_app/frontend && npm install

dev:
	$(PYTHON) -m sleepscape

lint:
	$(PYTHON) -m ruff check sleepscape_app/backend tests harness

format:
	$(PYTHON) -m ruff check --fix sleepscape_app/backend tests harness

typecheck:
	$(PYTHON) -m mypy

test:
	$(PYTHON) -m pytest -q -m "not e2e and not hardware and not soak and not chaos"

test-dsp:
	$(PYTHON) -m pytest -q -m dsp

test-integration:
	$(PYTHON) -m pytest -q -m integration

test-security:
	$(PYTHON) -m pytest -q -m security

test-e2e:
	cd sleepscape_app/frontend && npm test

test-performance:
	$(PYTHON) -m pytest -q -m performance

test-chaos:
	$(PYTHON) -m pytest -q -m chaos

test-soak:
	@echo "Soak tests are manual. Use python -m harness soak"

test-hardware:
	@echo "NOT_RUN: set HA_URL HA_TOKEN HA_TEST_MEDIA_PLAYER SLEEPSCAPE_STREAM_BASE_URL and confirm playback."

validate: lint test

build:
	cd sleepscape_app/frontend && npm run build

stop:
	@echo "Stop the process started with make dev"

reset:
	@echo "This removes data/dev and artifacts only."
	rm -rf artifacts data/dev
