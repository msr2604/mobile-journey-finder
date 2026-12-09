PY ?= .venv/bin/python

.PHONY: setup check lint types test

# mobile-journey-core comes from PyPI. Working on it too? make setup CORE="-e ../mobile-journey-core"
CORE ?= mobile-journey-core

setup:            ## create the virtual environment and install with the dev tools
	python3 -m venv .venv
	$(PY) -m pip install $(CORE) -e ".[dev]"

check: lint types test   ## everything CI runs

lint:
	$(PY) -m ruff check src tests

types:
	$(PY) -m mypy

test:
	$(PY) -m pytest
