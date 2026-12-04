.PHONY: install test run check-nebius frontend train bench bench-real build-data

VENV ?= .venv
PY = $(VENV)/bin/python

install:
	python3 -m venv $(VENV) && $(PY) -m pip install -r backend/requirements-dev.txt

test:
	cd backend && ../$(PY) -m pytest

run:
	cd backend && ../$(VENV)/bin/uvicorn app.main:app --port 8000

check-nebius:
	$(PY) scripts/check_nebius.py --ping

frontend:
	cd frontend && npm ci && npm run build

train:
	cd backend && ../$(PY) ../scripts/train_and_calibrate.py

bench:
	cd backend && ../$(PY) ../scripts/run_benchmark.py

bench-real:
	cd backend && ../$(PY) ../scripts/run_benchmark.py --real --sample 120

build-data:
	python3 data/spectov/scripts/build_enterprise_ext.py
