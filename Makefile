PY ?= ../.venv/bin/python

.PHONY: bootstrap test doctor manifest data-health ops risk paper reproduce

bootstrap:
	./scripts/bootstrap.sh

test:
	$(PY) -m pytest -q

doctor:
	$(PY) -m tw_futures doctor

manifest:
	$(PY) scripts/build_data_manifest.py

data-health:
	$(PY) scripts/data_steward.py --asof $$(date +%F)

ops:
	$(PY) scripts/ops_monitor.py

risk:
	$(PY) scripts/risk_manager.py

paper:
	$(PY) scripts/paper_daily.py

reproduce:
	./scripts/reproduce.sh
