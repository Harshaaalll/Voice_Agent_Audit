"""Talks to a Gemini model at Google through its REST API (`models/{model}:generateContent`).

Picked by a model name that starts with `gemini:`. What the caller says and the made-up loan details leave this
computer. The key comes only from the environment variable GEMINI_API_KEY and goes only into one request
header: never into an address, an error, a log or a file.
"""

from __future__ import annotations

import json
import os
import re
from http import HTTPStatus
from typing import Any
from urllib.parse import urlsplit

from vaa_reference_agent.llm import (
    OPTIONS,
    Answer,
    ConfigError,
    Message,
    ModelError,
    ToolRequest,
    bad_answer,
    check_base_url,
    decode_answer,
    is_loopback,
    post_json,
)
from vaa_reference_agent.prompt import SILENCE

PREFIX = "gemini:"
RECOMMENDED_GEMINI = "gemini:gemini-3.5-flash-lite"
KEY_VARIABLE = "GEMINI_API_KEY"
API_URL = "https://generativelanguage.googleapis.com"

# no slash and no colon: the name becomes a part of the address
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", re.ASCII)
_KEY = re.compile(r"[!-~]{1,500}", re.ASCII)
_VERSION = re.compile(r"gemini-(\d+)(?:\.(\d+))?-")

Json = dict[str, Any]


def _unavailable(code: str, message: str) -> ModelError:
    return ModelError(HTTPStatus.SERVICE_UNAVAILABLE, code, message)


def is_gemini(model: str) -> bool:
    return model.lower().startswith(PREFIX)


def generation_config(name: str) -> Json:
    """The same limits as the local model, with as little thinking as this model allows.

    Models differ in the thinking field they accept, and an unknown field is an error, so the name decides. Thinking
    counts against `maxOutputTokens`: it gets extra room, else it could use up the reply.
    """
    version = _VERSION.match(name)
    major, minor = (int(version[1]), int(version[2] or 0)) if version else (0, 0)
    thinking: Json | None = None
    room = 0
    if major >= 3:
        # only the Flash models know "minimal"
        thinking, room = ({"thinkingLevel": "minimal"}, 1000) if "flash" in name else ({"thinkingLevel": "low"}, 4000)
    elif (major, minor) == (2, 5):
        thinking, room = ({"thinkingBudget": 0}, 0) if "flash" in name else ({"thinkingBudget": 128}, 1000)
    config: Json = {"temperature": OPTIONS["temperature"], "maxOutputTokens": OPTIONS["num_predict"] + room}
    if thinking is not None:
        config["thinkingConfig"] = thinking
    return config


# ---------- what is sent ----------


def _model_parts(message: Message) -> list[Json]:
    if "raw" in message:
        return list(message["raw"])  # as Google sent them: Gemini 3 refuses a call without its thoughtSignature
    parts: list[Json] = [{"text": message["content"]}] if message["content"] else []
    for call in message.get("tool_calls", ()):
        function = call["function"]
        parts.append({"functionCall": {"name": function["name"], "args": function["arguments"]}})
    return parts


def _contents(messages: list[Message]) -> list[Json]:
    """The call so far in Google's form. All results of one round go into one user turn, in the order of the calls."""
    contents: list[Json] = []
    ids: list[Any] = []  # of the calls whose results come next
    results: list[Json] = []
    for message in messages:
        if message["role"] == "tool":
            result: Json = {"name": message["tool_name"], "response": json.loads(message["content"])}
            call_id = ids.pop(0) if ids else None
            if call_id is not None:
                result["id"] = call_id
            if not results:
                contents.append({"role": "user", "parts": results})
            results.append({"functionResponse": result})
        elif message["role"] == "assistant":
            parts = _model_parts(message)
            ids = [part["functionCall"].get("id") for part in parts if "functionCall" in part]
            results = []
            if contents and contents[-1]["role"] == "model":
                contents[-1]["parts"] += parts  # a call must follow a user turn, not another model turn
            elif parts:
                contents.append({"role": "model", "parts": parts})
        elif message["content"]:  # an empty text is not allowed
            contents.append({"role": "user", "parts": [{"text": message["content"]}]})
    first = contents[0] if contents else {}
    if first.get("role") == "model" and any("functionCall" in part for part in first["parts"]):
        # only when old turns were left out: Google refuses a call that follows no user turn (measured: status 400)
        contents.insert(0, {"role": "user", "parts": [{"text": SILENCE}]})
    return contents


def make_payload(name: str, messages: list[Message], tools: list[Json] | None) -> Json:
    system = [{"text": m["content"]} for m in messages if m["role"] == "system"]
    payload: Json = {
        "systemInstruction": {"parts": system},
        "contents": _contents([m for m in messages if m["role"] != "system"]),
        "generationConfig": generation_config(name),
    }
    if tools is not None:
        payload["tools"] = [{"functionDeclarations": [tool["function"] for tool in tools]}]
    return payload


# ---------- what comes back ----------


def _check_status(status: int, body: bytes) -> None:
    if status == HTTPStatus.OK:
        return
    if status == HTTPStatus.TOO_MANY_REQUESTS:
        raise _unavailable("model_quota", "The AI model's free limit is reached. Try again later.")
    # a wrong key is a 400 with this reason, a blocked one a 403
    refused = status == HTTPStatus.BAD_REQUEST and b"API_KEY_INVALID" in body
    if refused or status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
        raise _unavailable(
            "model_key_refused", f"Google refused the key. Check {KEY_VARIABLE}, then start the bot again."
        )
    if status == HTTPStatus.NOT_FOUND:
        raise _unavailable("model_not_installed", "Google has no AI model with this name.")
    if status == HTTPStatus.SERVICE_UNAVAILABLE:
        raise _unavailable("model_unreachable", "Google's AI is too busy. Try again later.")
    error = bad_answer()
    error.server_fault = status >= HTTPStatus.INTERNAL_SERVER_ERROR
    raise error


def _tool_request(call: object) -> ToolRequest:
    name = call.get("name") if isinstance(call, dict) else None
    if not isinstance(call, dict) or not isinstance(name, str) or not name.strip():
        raise bad_answer()
    args = call.get("args", {})  # Google may leave out what is empty
    return ToolRequest(name, args if isinstance(args, dict) else None)


def read_gemini_answer(status: int, body: bytes) -> Answer:
    """Turn an HTTP reply of `generateContent` into an Answer. Raises ModelError for anything unusable."""
    _check_status(status, body)
    try:
        reply = decode_answer(body)
    except (ValueError, RecursionError):
        raise bad_answer() from None
    if not isinstance(reply, dict):
        raise bad_answer()
    feedback, candidates = reply.get("promptFeedback"), reply.get("candidates")
    blocked = isinstance(feedback, dict) and feedback.get("blockReason")
    if blocked or not isinstance(candidates, list) or not candidates or not isinstance(candidates[0], dict):
        raise bad_answer()
    finish, content = candidates[0].get("finishReason", "STOP"), candidates[0].get("content", {})
    parts = content.get("parts", []) if isinstance(content, dict) else None
    if finish not in ("STOP", "MAX_TOKENS") or not isinstance(parts, list):
        raise bad_answer()
    text = ""
    calls = []
    for part in parts:
        if not isinstance(part, dict):
            raise bad_answer()
        if "functionCall" in part:
            calls.append(_tool_request(part["functionCall"]))
        elif "text" in part and not part.get("thought"):
            if not isinstance(part["text"], str):
                raise bad_answer()
            text += part["text"]
    text = text.strip()
    if finish == "MAX_TOKENS" and not text and not calls:
        raise bad_answer()
    return Answer(text, tuple(calls), raw=parts if calls else None)


class GeminiModel:
    """A model at Google. A new connection for every call; no retries. `base_url` is for tests: only this computer."""

    def __init__(self, name: str, key: str, base_url: str | None = None) -> None:
        name = name.lower()  # Google's names have no capitals
        model = name.removeprefix(PREFIX)
        if not is_gemini(name) or not _NAME.fullmatch(model):
            raise ConfigError(f"the model name is not valid; it should look like {RECOMMENDED_GEMINI}")
        if not _KEY.fullmatch(key):
            raise ConfigError(f"{KEY_VARIABLE} is missing or not a key; a gemini: model needs one from Google")
        if base_url is not None and not is_loopback(urlsplit(check_base_url(base_url)).hostname or ""):
            raise ConfigError("Gemini runs only at Google's own address")
        self._name = name
        self._model = model
        self._key = key
        self._url = f"{(base_url or API_URL).rstrip('/')}/v1beta/models/{model}:generateContent"

    @classmethod
    def from_env(cls, name: str) -> GeminiModel:
        return cls(name, os.environ.get(KEY_VARIABLE, "").strip())

    @property
    def name(self) -> str:
        return self._name

    @property
    def options(self) -> Json:
        return generation_config(self._model)

    def chat(self, messages: list[Message], tools: list[Json] | None, timeout: float) -> Answer:
        payload = make_payload(self._model, messages, tools)
        try:
            status, body = post_json(self._url, payload, timeout, {"x-goog-api-key": self._key})
        except ModelError as e:
            if e.code == "model_unreachable":
                message = "Google's AI cannot be reached. Check the internet connection."
                raise _unavailable(e.code, message) from None
            raise
        return read_gemini_answer(status, body)
