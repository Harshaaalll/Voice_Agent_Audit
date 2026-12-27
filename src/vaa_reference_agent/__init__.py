"""Reference agent STUB (the "V2.2 stub" in docs/PLAN.md).

A tiny stdlib HTTP app that implements the agent adapter contract v1 (docs/ARCHITECTURE.md section 3):
`POST /turn`, `POST /reset`, `GET /healthz`. Replies are rule-based keyword matches, not an LLM: it exists
so the harness, compose file and CI have a real agent to talk to. The real reference agent (LLM, five tools,
fictional lender state) replaces it in phase V2.

Run: `python -m vaa_reference_agent` (env AGENT_HOST, default 127.0.0.1; AGENT_PORT, default 8080).
"""

from vaa_reference_agent.server import make_server
from vaa_reference_agent.stub import SCHEMA_VERSION, RequestError, TurnRequest, parse_turn_request, reply

__all__ = ["SCHEMA_VERSION", "RequestError", "TurnRequest", "make_server", "parse_turn_request", "reply"]
