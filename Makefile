SHELL := /bin/bash
PYTHON ?= python3

.PHONY: install render preflight up down test test-live

install:
	$(PYTHON) -m pip install -e ".[dev]"

render:
	$(PYTHON) -m evpnlab render

preflight:
	$(PYTHON) -m evpnlab preflight

up:
	$(PYTHON) -m evpnlab deploy

down:
	$(PYTHON) -m evpnlab destroy

test:
	$(PYTHON) -m pytest -q -m "not live"

test-live:
	RUN_LIVE=1 $(PYTHON) -m pytest -q -m live -s
