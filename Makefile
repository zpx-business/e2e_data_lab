PY := .venv/bin/python

.PHONY: setup init run test verify ingest seed clean

setup:
	python3 -m venv .venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -r requirements.txt

init:
	$(PY) scripts/init_db.py

seed:
	$(PY) scripts/generate_seed.py

run:
	$(PY) -m uvicorn app.main:app --reload

test:
	$(PY) -m pytest -q

verify:
	$(PY) scripts/verify_project.py

ingest:
	$(PY) -m ingest.run_all --source all

clean:
	rm -f data/dragon.db
	rm -rf .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
