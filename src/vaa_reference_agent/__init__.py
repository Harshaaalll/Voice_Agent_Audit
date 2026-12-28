"""Reference agent: a practice bot for a fictional lender, to test the harness against.

A small HTTP app that implements the agent adapter contract v1 (docs/ARCHITECTURE.md section 3): `POST /turn`,
`POST /reset`, `GET /healthz`. It has two modes, chosen once at startup:

- stub (default): rule-based keyword matches, no AI, no state. For CI, the compose file and offline use.
- language model (`AGENT_MODEL=qwen3:1.7b` or `--model qwen3:1.7b`): a local model through Ollama, with five tools that
  really change the state of a fictional account. It makes real mistakes; finding them is the harness's job. With
  `gemini:gemini-3.5-flash-lite` and a key in GEMINI_API_KEY the model runs at Google instead.

Modules: contract (requests), stub, llm (Ollama client, HTTP), gemini (client for Google), tools, state,
prompt, loop (one turn), page (`GET /`), server.

Run: `python -m vaa_reference_agent` (env AGENT_HOST, default 127.0.0.1; AGENT_PORT, default 8080; see `--help`).
"""

from vaa_reference_agent.contract import SCHEMA_VERSION, RequestError, TurnRequest, parse_turn_request
from vaa_reference_agent.server import make_server
from vaa_reference_agent.stub import reply

__all__ = ["SCHEMA_VERSION", "RequestError", "TurnRequest", "make_server", "parse_turn_request", "reply"]
