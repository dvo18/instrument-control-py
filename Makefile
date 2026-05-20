.PHONY: install test run clean

install:
	python3 -m venv venv
	venv/bin/pip install --upgrade pip
	venv/bin/pip install pytest

test:
	venv/bin/python -m pytest tests/ -v

run:
	venv/bin/python scripts/power_sweep.py

clean:
	rm -rf venv __pycache__ .pytest_cache
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -name "*.pyc" -delete
	rm -f reports/*.csv