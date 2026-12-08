PY ?= .venv/bin/python

.PHONY: setup check lint types test

# mobile-journey-core is not on PyPI yet: a local copy beside this one, or
# make setup CORE="mobile-journey-core @ git+https://github.com/msr2604/mobile-journey-core"
CORE ?= -e ../mobile-journey-core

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
