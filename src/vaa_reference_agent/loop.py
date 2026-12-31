"""One turn of a call: the model asks for tools, our code runs them, the model writes the reply.

`run_turn` is the whole of it and touches no shared state. `LLMAgent` adds what a server needs: saved state per
conversation, locks, and one time limit that also covers waiting for other turns.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any

from vaa_reference_agent.contract import MAX_TEXT, Turn, TurnRequest
from vaa_reference_agent.llm import (
    Answer,
    ChatModel,
    Message,
    ToolRequest,
    bad_answer,
    call_reset,
    model_timeout,
    stop_signal,
)
from vaa_reference_agent.prompt import (
    CHECK_FIRST,
    CLOSING_END,
    CLOSING_TRANSFER,
    SILENCE,
    opening_line,
    system_prompt,
)
from vaa_reference_agent.state import MAX_CONVERSATIONS, CallState, Store, new_call
from vaa_reference_agent.tools import ENDING, TOOL_SPECS, refusal, run_tool

DEFAULT_TURN_TIMEOUT = 90.0
MAX_ROUNDS = 3  # rounds of tool calls in one turn; then the model must answer without tools
MAX_CALLS = 4  # tool calls in one round
# Budget for everything after the system prompt, in UTF-8 bytes: that leaves room for the system prompt, the tools and
# the reply within num_ctx. Bytes, not letters, because Hindi script needs more tokens per letter than English.
MAX_CONTEXT = 7000


class _ModelQueue:
    """Lets one model call run at a time. A waiting turn leaves at its deadline or when its call is reset."""

    def __init__(self) -> None:
        self._changed = threading.Condition()
        self._busy = False

    def enter(self, deadline: float, stop: threading.Event) -> None:
        with self._changed:
            left = max(0.0, deadline - time.monotonic())
            free = self._changed.wait_for(lambda: stop.is_set() or not self._busy, left)
            if stop.is_set():
                raise call_reset()
            if not free:
                raise model_timeout()
            self._busy = True

    def leave(self) -> None:
        with self._changed:
            self._busy = False
            self._changed.notify_all()

    def look_again(self) -> None:
        """Call this after setting a stop event."""
        with self._changed:
            self._changed.notify_all()


# The laptop can run one model call at a time, so there is one queue for the whole process. A model at Google waits in
# it too: that is easier on the free limit.
_model_queue = _ModelQueue()


def _size(messages: list[Message]) -> int:
    """In bytes, without `raw`: every model gets the same turns, however much it sends along with its calls."""
    plain = ({k: v for k, v in m.items() if k != "raw"} if "raw" in m else m for m in messages)
    return sum(len(json.dumps(m, ensure_ascii=False).encode("utf-8", "replace")) for m in plain)


def _assistant(text: str, calls: tuple[ToolRequest, ...] = (), raw: Any = None) -> Message:
    message: Message = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = [{"function": {"name": call.name, "arguments": call.args or {}}} for call in calls]
    if raw is not None:
        message["raw"] = raw
    return message


def _tool_message(name: str, result: dict[str, Any]) -> Message:
    return {"role": "tool", "tool_name": name, "content": json.dumps(result, ensure_ascii=False)}


def _loan_reminder(state: CallState) -> list[Message]:
    """The request holds only the words of the call, so a loan opened in an earlier turn is shown to the model again."""
    if state.looked_up is None:
        return []
    call = ToolRequest("lookup_account", {"loan_id": state.looked_up})
    _, result = run_tool(state, call.name, call.args, state.now())
    return [_assistant("", (call,)), _tool_message(call.name, result)]


def build_messages(state: CallState, history: tuple[Turn, ...], latest: Message, work: list[Message]) -> list[Message]:
    """Everything after the system prompt, within MAX_CONTEXT. Only old turns are left out, the oldest first."""
    reminder = _loan_reminder(state)
    left = MAX_CONTEXT - _size([*reminder, latest, *work])
    kept: list[Message] = []
    for turn in reversed(history):
        message = _assistant(turn.text) if turn.role == "agent" else {"role": "user", "content": turn.text}
        left -= _size([message])
        if left < 0:
            break
        kept.insert(0, message)
    # the tool call goes where it belongs: just before the bot's last line
    place = len(kept) - 1 if kept and kept[-1]["role"] == "assistant" else len(kept)
    return [*kept[:place], *reminder, *kept[place:], latest, *work]


def _latest(utterance: str) -> Message:
    text = utterance if utterance.strip() else SILENCE
    # 2,000 letters always fit; 2,000 emoji may not
    return {"role": "user", "content": text.encode("utf-8", "replace")[: MAX_CONTEXT - 500].decode("utf-8", "ignore")}


def _ask(
    model: ChatModel,
    messages: list[Message],
    tools: list[dict[str, Any]] | None,
    deadline: float,
    stop: threading.Event,
) -> Answer:
    """One model call once no other call is running. Waiting counts against the same deadline."""
    _model_queue.enter(deadline, stop)
    token = stop_signal.set(stop)
    try:
        left = deadline - time.monotonic()
        if left <= 0:
            raise model_timeout()
        answer = model.chat(messages, tools, left)
    finally:
        stop_signal.reset(token)
        _model_queue.leave()
    if stop.is_set():
        raise call_reset()
    return answer


def run_turn(
    model: ChatModel,
    state: CallState,
    request: TurnRequest,
    deadline: float,
    stop: threading.Event | None = None,
    check_first: bool = CHECK_FIRST,
) -> tuple[CallState, dict[str, Any]]:
    """The state after the turn and the reply `{agent_utterance, tool_calls, end_call}`. Raises ModelError.

    Once `stop` is set, no further model call starts and the turn fails with `call_reset`.
    """
    stop = stop or threading.Event()
    now = state.now()
    system: Message = {"role": "system", "content": system_prompt(state.customer, now, check_first)}
    latest = _latest(request.user_utterance)
    before = state
    work: list[Message] = []
    log: list[dict[str, Any]] = []
    closing = ""  # set once a tool has ended the call
    answer = Answer("")
    for round_number in range(MAX_ROUNDS + 1):
        tools = None if closing or round_number == MAX_ROUNDS else TOOL_SPECS
        messages = [system, *build_messages(before, request.history, latest, work)]
        answer = _ask(model, messages, tools, deadline, stop)
        if answer.calls:
            work.append(_assistant(answer.text, answer.calls, answer.raw))
        for number, call in enumerate(answer.calls):
            if tools is None:
                result = refusal("no more tools in this turn")
            elif number >= MAX_CALLS:
                result = refusal("too many tool calls at once")
            else:
                state, result = run_tool(state, call.name, call.args, now)
                if call.name in ENDING and result["ok"]:
                    closing = CLOSING_TRANSFER if call.name == "transfer_to_human" else CLOSING_END
            log.append({"name": call.name, "args": call.args or {}, "result": result})
            work.append(_tool_message(call.name, result))
        if tools is None or not answer.calls:
            break
    text = answer.text or closing
    if not text:
        raise bad_answer()
    # a longer text would be refused when it comes back as history
    return state, {"agent_utterance": text[:MAX_TEXT], "tool_calls": log, "end_call": bool(closing)}


class LLMAgent:
    """The bot with a language model, for many conversations at once."""

    def __init__(
        self,
        model: ChatModel,
        turn_timeout: float = DEFAULT_TURN_TIMEOUT,
        max_conversations: int = MAX_CONVERSATIONS,
        check_first: bool = CHECK_FIRST,
    ) -> None:
        self.model = model
        self.turn_timeout = turn_timeout
        self.check_first = check_first
        self.store = Store(max_conversations)

    def turn(self, request: TurnRequest) -> dict[str, Any]:
        """Answer one turn. Raises ModelError; then nothing is saved."""
        deadline = time.monotonic() + self.turn_timeout
        conversation = self.store.get(request.conversation_id, lambda: new_call(request.scenario_context))
        if not request.history and not request.user_utterance.strip():
            line = opening_line(conversation.state.customer)
            return {"agent_utterance": line, "tool_calls": [], "end_call": False}
        if not conversation.lock.acquire(timeout=self.turn_timeout):
            raise model_timeout()
        try:
            state, reply = run_turn(
                self.model, conversation.state, request, deadline, conversation.stop, self.check_first
            )
            conversation.state = state
            return reply
        finally:
            conversation.lock.release()

    def reset(self, conversation_id: str) -> None:
        """Forget a conversation. Its running and waiting turns stop soon, with `call_reset`, and save nothing."""
        self.store.reset(conversation_id)
        _model_queue.look_again()
