.PHONY: help install-hooks type-check type-check-watch ruff qa testall test pdb coverage docker-build docker-run bump-patch bump-minor bump-major release clean clean-pyc clean-test


help:  ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "%-20s %s\n", $$1, $$2}'

install-hooks:  ## Configure git to use .githooks/
	git config core.hooksPath .githooks

type-check:  ## Type check with pyright
	uv run pyright

type-check-watch:  ## Type check in watch mode
	uv run pyright --watch

ruff:  ## Run ruff checks
	uv run ruff format --check --diff .
	uv run ruff check .

qa:  ## Format, lint, type check, and test
	uv run ruff format .
	uv run ruff check . --fix
	uv run ruff check --select I --fix .
	uv run pyright
	uv run pytest

testall:  ## Run tests for all supported Python versions
	uv run --python=3.12 pytest
	uv run --python=3.13 pytest

test:  ## Run tests (pass ARGS="..." for extra arguments)
	uv run pytest $(ARGS)

pdb:  ## Run tests dropping into debugger on failure
	uv run pytest --pdb --maxfail=10 $(ARGS)

coverage:  ## Run tests with HTML coverage report
	uv run pytest --cov-report=html


docker-build:  ## Build the Docker image locally
	docker build -t dri-timeseries-processor:dev .

docker-run:  ## Run the Docker image locally
	docker run --rm dri-timeseries-processor:dev

bump-patch:  ## Bump patch version (0.0.x), commit, and create CHANGELOG stub
	uv run scripts/bump.py patch

bump-minor:  ## Bump minor version (0.x.0), commit, and create CHANGELOG stub
	uv run scripts/bump.py minor

bump-major:  ## Bump major version (x.0.0), commit, and create CHANGELOG stub
	uv run scripts/bump.py major

release:  ## Tag, push, and create a GitHub release
	uv run scripts/release.py


clean: clean-pyc clean-test  ## Remove Python and test artifacts

clean-pyc:  ## Remove Python file artifacts
	find . -name '*.pyc' -exec rm -f {} +
	find . -name '*.pyo' -exec rm -f {} +
	find . -name '*~' -exec rm -f {} +
	find . -name '__pycache__' -exec rm -fr {} +

clean-test:  ## Remove test and coverage artifacts
	find . -name '.coverage' -exec rm -f {} +
	find . -name '.coverage.*' -exec rm -f {} +
	rm -fr htmlcov/ .pytest_cache
	find . -name '.benchmarks' -exec rm -fr {} +

vulture:  ## Detect any dead code in the repository
	@echo "Minimum confidence [default: 60%]: <leave blank for default>"; \
	read MINCONF; \
	MINCONF=$${MINCONF:-60}; \
	uvx vulture src/ --min-confidence $$MINCONF; \
	uvx vulture tests/ --min-confidence $$MINCONF; \
	true
