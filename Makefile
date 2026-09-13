.PHONY: install test lint scan daemon clean

install:
	python3 -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install -e ".[dev]"
	@echo "Use: .venv/bin/cta --help"

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests

scan:
	.venv/bin/cta scan

daemon:
	.venv/bin/cta daemon

clean:
	rm -rf .pytest_cache .ruff_cache **/__pycache__
