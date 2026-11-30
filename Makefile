.PHONY: install lint fmt test pre-commit

install:
	pip install -e ".[dev]"

lint:
	ruff check . && black --check .

fmt:
	black . && ruff check --fix .

test:
	pytest -v

pre-commit:
	pre-commit run --all-files
