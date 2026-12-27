# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Run it locally
```
git clone https://github.com/Harshaaalll/Voice_Agent_Audit.git
cd Voice_Agent_Audit
pip install -e ".[dev]"
vaa gen --n 120 && vaa run      # mock backend, no API key needed
```

## Run the tests
With uv (`uv sync --extra rag --extra service` once; plain `uv sync` is enough for lint, typecheck and unit tests):
```
make lint typecheck test-unit                              # with make
uv run python scripts/dev.py lint typecheck test-unit      # without make (Windows)
```
`tests/unit/` is offline and must stay under 60 s. Its conftest blocks connections, UDP sends and DNS lookups to any
non-loopback host (loopback stays allowed for asyncio and in-process test clients; child processes are not covered),
and HTTP is replayed from `tests/cassettes/`. Plain `pytest` from the repo root runs only `tests/unit`.
Markers: `unit`, `eval_smoke`, `eval_full`, `slow`, `legacy`. Legacy tests live in `tests/legacy/`; run them one
file per process (`make test-legacy` / `dev.py test-legacy`), because the whole suite in one process can hang on machines
with little RAM. The slow fuzz test runs with `make test-slow`; `make test-full` runs unit + legacy + slow.
Re-recording cassettes makes live calls with your keys: `make rerecord` / `dev.py rerecord` (guard off,
`VCR_RECORD_MODE=all`), then review `git diff tests/cassettes` before committing.
`ruff` and `mypy` cover `src/vaa` and `src/vaa_reference_agent` (both strict), `tests/unit` and `scripts`;
`src/vaa_legacy` is archived as-is. `vaa` and `vaa_reference_agent` must not import each other (`tests/unit/test_package_boundary.py`).
Optional hooks: `uv tool install pre-commit && pre-commit install`.

## Open a pull request
1. Branch from `main`, make one change, add or update tests.
2. Confirm the relevant tests pass.
3. Describe what changed and why. Label any numbers as mock-backend or unreviewed.

Do not commit secrets (`.env` is gitignored). Everything in `data/` is synthetic.

## Reporting issues
Use the issue templates. Questions go in GitHub Discussions. I aim to reply to new issues within a day (best effort, one maintainer).
