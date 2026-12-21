# Developer tasks. Without `make` (e.g. Windows) use the same targets via:
#   uv run python scripts/dev.py <target>
.PHONY: dev lint format typecheck test-unit eval-smoke test-smoke test-legacy test-slow test test-full rerecord

dev:
	uv sync --extra rag --extra service   # plain `uv sync` is exact and would drop the legacy extras

lint:
	uv run python scripts/dev.py lint

format:
	uv run python scripts/dev.py format

typecheck:
	uv run python scripts/dev.py typecheck

test-unit:
	uv run python scripts/dev.py test-unit

eval-smoke:
	uv run python scripts/dev.py eval-smoke

test-smoke: eval-smoke   # older name

# legacy tests, one process per file (low-RAM safe); needs the rag + service extras
test-legacy:
	uv run --extra rag --extra service python scripts/dev.py test-legacy

# the slow legacy fuzz test (minutes)
test-slow:
	uv run --extra rag --extra service python scripts/dev.py test-slow

test: test-unit test-legacy

test-full: test-unit test-legacy test-slow

# LIVE calls with your keys; network guard off, VCR_RECORD_MODE=all. Review `git diff tests/cassettes` after.
rerecord:
	uv run python scripts/dev.py rerecord
