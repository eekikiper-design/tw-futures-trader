PY ?= ../.venv/bin/python

.PHONY: bootstrap test doctor config-check read-model execution-check validate release manifest data-health ops risk paper reproduce

bootstrap:
	./scripts/bootstrap.sh

test:
	$(PY) -m pytest -q

doctor:
	$(PY) -m tw_futures doctor

config-check:
	$(PY) -m tw_futures.project_config

read-model:
	$(PY) scripts/build_read_model.py

validate:
	$(PY) scripts/validation_suite.py

release:
	./scripts/release.sh

execution-check:
	$(PY) scripts/execution_check.py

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
