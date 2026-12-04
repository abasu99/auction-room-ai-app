PYTHON := .venv/bin/python

.PHONY: setup ingest dev test lint typecheck eval
setup:
	uv venv --python 3.11
	uv pip sync requirements.txt
	npm --prefix frontend ci

ingest:
	$(PYTHON) -m scripts.ingest_cricsheet
	$(PYTHON) -m scripts.generate_docs

dev:
	@if [ -f .env ]; then set -a; . ./.env; set +a; fi; \
	$(PYTHON) -m uvicorn backend.app.api.main:app --port 8000 & api=$$!; \
	npm --prefix frontend run dev & ui=$$!; \
	trap 'kill $$api $$ui 2>/dev/null || true' EXIT INT TERM; wait

test:
	LLM_PROVIDER=fake $(PYTHON) -m pytest -q

lint:
	.venv/bin/ruff check backend scripts eval

typecheck:
	.venv/bin/mypy backend scripts eval
	npm --prefix frontend run typecheck

eval:
	LLM_PROVIDER=fake $(PYTHON) -m eval.run
	$(PYTHON) -m eval.chat_retrieval
	LLM_PROVIDER=fake $(PYTHON) -m eval.history


.PHONY: history validate-data
CRICSHEET_ARCHIVE ?= data/history/ipl-2022-2026.zip
history:
	$(PYTHON) -m scripts.ingest_cricsheet "$(CRICSHEET_ARCHIVE)" --history

validate-data: history
	$(PYTHON) -m scripts.validate_history


.PHONY: handbook
handbook: history
	$(PYTHON) -m scripts.build_ipl_handbook --expanded
