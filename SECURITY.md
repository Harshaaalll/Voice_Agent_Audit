# Security policy

Voice Agent Audit is a personal, open-source evaluation kit. It is work in progress (pre-1.0) and runs on synthetic data only.

## Supported versions
Only the latest commit on `main` gets fixes. There are no maintained release branches yet.

## Reporting a problem
Please report security problems privately, not in a public issue:
GitHub > this repository > **Security** > **Report a vulnerability** (private vulnerability reporting).

Include what you found, how to reproduce it and what it affects. I aim to reply within 7 days. This is a one-person
project, so fixes are best effort and there is no bug bounty.

## What counts
- Secrets or personal data in the repository or its history.
- A way for test data or human-label files to leak into a Docker image or a published artefact.
- Code execution, path traversal or crashes from input sent to the service (`src/vaa_legacy/service`) or the
  reference agent stub (`src/vaa_reference_agent`).
- The offline unit tests reaching the network.
- The web demo (`web/`) sending a user's API key anywhere other than the model provider they chose.

## Out of scope
- Findings that need a key, `.env` file or machine you already control.
- Denial of service on a laptop-only dev server. The agent stub and service are for local use; compose publishes
  them on 127.0.0.1 only. Do not expose them to the internet.
- Model outputs. The kit grades agents; it does not promise that any graded agent is safe.

## How the project protects itself
- `.env` and `deploy/.env` are gitignored; only `*.env.example` files with placeholders are committed.
- The web demo keeps an optional Gemini key in memory only (never stored, never logged).
- `.dockerignore` is an allow-list, so only code, prompts and `data/scenarios.jsonl` enter the images.
- Images run as a non-root user.
- Unit tests block non-loopback network access.
