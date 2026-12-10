.PHONY: dev test lint image
dev:
	uv run --python 3.11 pixmeld serve
test:
	uv run --python 3.11 pytest -q
lint:
	uv run ruff check .
	uv run ruff format --check .
image:
	docker compose up --build -d --wait
