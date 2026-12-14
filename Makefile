.PHONY: setup doctor demo test live clean

# Install the pinned OpenMinion and this starter into .venv, then write the project config.
setup:
	uv sync --extra dev
	uv run starter init

# First-run checks with fixes. No model is called.
doctor:
	uv run starter doctor

# The example agent on a real OpenMinion error (local profile).
demo:
	uv run starter explain "ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'"

# Offline tests: no model, no network.
test:
	uv run pytest

# Live tests against your local Ollama model.
live:
	uv run pytest -m live

clean:
	rm -rf .starter reports/drafts
