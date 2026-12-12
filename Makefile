.PHONY: dev test lint image
dev:
	uv run --python 3.13 pixmeld serve
test:
	uv run --python 3.13 pytest -q
lint:
	uv run ruff check .
	uv run ruff format --check .
image:
	docker compose up --build -d --wait
