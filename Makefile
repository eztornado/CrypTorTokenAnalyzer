.PHONY: install test lint scan daemon docker-build docker-up docker-down docker-logs clean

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

docker-build:
	docker build -t cryptor-token-analyzer:local .

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

docker-logs:
	docker compose logs -f app

clean:
	rm -rf .pytest_cache .ruff_cache **/__pycache__
