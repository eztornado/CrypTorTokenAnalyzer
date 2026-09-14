.PHONY: install test lint scan daemon web-install web-dev web-build docker-build docker-up docker-down docker-logs clean

install:
	python3 -m venv .venv
	.venv/bin/pip install -U pip
	.venv/bin/pip install -e ".[dev,web]"
	@echo "Use: .venv/bin/cta --help"

test:
	.venv/bin/pytest -q

lint:
	.venv/bin/ruff check src tests

scan:
	.venv/bin/cta scan

daemon:
	.venv/bin/cta daemon

web-install:
	cd web && npm ci

web-dev:
	.venv/bin/python -m cta.web & cd web && npm run dev

web-build:
	cd web && npm run build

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
