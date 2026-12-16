PY := .venv/bin/python

.PHONY: all test parity c8 faults ltt calibration certify sensitivity learned segments monitor site docs clean

all: test c8 faults ltt calibration certify sensitivity learned segments monitor site docs

test:
	$(PY) -m pytest -q

c8:
	$(PY) scripts/calibrate_c8.py

faults:
	$(PY) scripts/fault_suite.py

ltt:
	$(PY) scripts/ltt_toy.py

calibration:
	$(PY) scripts/calibration.py

certify:
	rm -f reports/certify.npz
	$(PY) scripts/certify.py

sensitivity:
	rm -f reports/sensitivity.npz
	$(PY) scripts/sensitivity.py

learned:
	$(PY) scripts/train_forecaster.py
	rm -f reports/certify_learned.npz
	$(PY) scripts/certify.py --learned
	$(PY) scripts/compare_forecasters.py

segments:
	$(PY) scripts/segments.py

monitor:
	$(PY) scripts/monitor_fleet.py

# parity runs between the two exports: export_story copies reports/parity.json into the demo
site:
	$(PY) scripts/export_site.py
	node tests/parity/parity.mjs
	$(PY) scripts/export_story.py

docs:
	$(PY) scripts/render_docs.py

parity:
	node tests/parity/parity.mjs

clean:
	rm -rf reports/*.npz .pytest_cache
