"""Convert a run's events to the AI SDK UI message stream (what useChat reads).

Runs store LangChain message chunks (app/agent/runs.py); each reader converts
them from the start. The parts build, in useChat, the same assistant
UIMessage that `to_ui_messages` later produces from the saved turn: its id is
the first AI message's id, each AI message is a step, tool calls are
`dynamic-tool` parts.
"""

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, cast

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    ToolMessage,
    ToolMessageChunk,
)

Part = dict[str, Any]

# Response headers of the UI message stream.
UI_MESSAGE_STREAM_HEADERS = {
    "cache-control": "no-cache",
    "x-vercel-ai-ui-message-stream": "v1",
    "x-accel-buffering": "no",
}

# Serialized messages (`model_dump()`) by their `type`. Others (the user's
# input) are not part of the reply.
_MESSAGE_TYPES: dict[str, type[BaseMessage]] = {
    "AIMessageChunk": AIMessageChunk,
    "ai": AIMessage,
    "ToolMessageChunk": ToolMessageChunk,
    "tool": ToolMessage,
}


async def to_ui_message_sse(
    events: AsyncIterator[tuple[str, str]],
) -> AsyncIterator[str]:
    """A run's (event, JSON data) pairs as UI message stream SSE, ending with [DONE]."""
    stream = UIMessageStream()
    async for event, data in events:
        for part in stream.feed_event(event, json.loads(data)):
            yield f"data: {json.dumps(part)}\n\n"
        if event == "end":
            yield "data: [DONE]\n\n"


# Not shown to the client: details go to the server log.
ERROR_TEXT = "An error occurred."
# The worker stopped before the reply was done (shutdown, crash).
INTERRUPTED_TEXT = "The reply was interrupted."


@dataclass
class _ToolCall:
    id: str
    name: str
    args: str = ""
    # Complete input, when the message carried parsed args.
    input: Any = None


@dataclass
class UIMessageStream:
    """Feed it stream messages in order; it returns the parts to send."""

    message_id: str | None = None
    _started: bool = False
    _step_id: str | None = None
    # (kind, block index) of the text/reasoning part being streamed, and its id.
    _open: tuple[str, Any] | None = None
    _open_id: str = ""
    _part_count: int = 0
    # This step's tool calls, keyed by block index (chunks after the first
    # carry only the index).
    _tool_calls: dict[Any, _ToolCall] = field(default_factory=lambda: {})

    _errored: bool = False

    def feed_event(self, event: str, data: Any) -> list[Part]:
        """Parts for one run event (see app/agent/runs.py)."""
        if event == "messages":
            message_type = _MESSAGE_TYPES.get(data[0]["type"])
            if message_type is None:
                return []
            return self.feed(message_type.model_validate(data[0]))
        if event == "error":
            self._errored = True
            # The message is ours (runs.ERROR, runs.INTERRUPTED), never the
            # underlying exception's.
            return self.error(data.get("message") or ERROR_TEXT)
        if event == "end":
            # After an error the stream just ends. A cancelled run ends like a
            # finished one: the events do not tell them apart.
            return [] if self._errored else self.finish()
        return []

    def feed(self, message: BaseMessage) -> list[Part]:
        if isinstance(message, AIMessage):
            return self._ai(message)
        if isinstance(message, ToolMessage):
            return [*self._end_step(), *self._tool_result(message)]
        # Input messages (the user's) are not part of the reply.
        return []

    def finish(self) -> list[Part]:
        # finishReason tells the client a reply that ended from one whose
        # stream was cut (no finish part), as AI SDK's own streams do.
        finish = {"type": "finish", "finishReason": "stop"}
        return [*self._start(), *self._end_step(), finish]

    def abort(self) -> list[Part]:
        return [*self._start(), *self._end_step(), {"type": "abort"}]

    def error(self, text: str = ERROR_TEXT) -> list[Part]:
        return [*self._start(), {"type": "error", "errorText": text}]

    def _start(self, message_id: str | None = None) -> list[Part]:
        if self._started:
            return []
        self._started = True
        self.message_id = message_id
        if message_id is None:
            return [{"type": "start"}]
        return [{"type": "start", "messageId": message_id}]

    def _ai(self, message: AIMessage) -> list[Part]:
        if not message.id:
            raise ValueError("AI message has no id")
        parts = self._start(message.id)
        if message.id != self._step_id:
            parts += self._end_step()
            self._step_id = message.id
            parts.append({"type": "start-step"})
        for raw in message.content_blocks:
            block = cast(dict[str, Any], raw)
            kind = block["type"]
            if kind == "text" and block.get("text"):
                parts += self._delta("text", block, block["text"])
            elif kind == "reasoning" and block.get("reasoning"):
                parts += self._delta("reasoning", block, block["reasoning"])
            elif kind == "tool_call_chunk":
                parts += self._tool_call_chunk(block)
            elif kind == "tool_call":
                # A whole message (a model that did not stream).
                parts += self._close()
                call = _ToolCall(block["id"], block["name"], input=block["args"])
                self._tool_calls[block["id"]] = call
                parts.append(self._tool_input_start(call))
        return parts

    def _delta(self, kind: str, block: dict[str, Any], text: str) -> list[Part]:
        parts: list[Part] = []
        key = (kind, block.get("index"))
        if self._open != key:
            parts += self._close()
            self._open = key
            self._open_id = f"{self._part_count}"
            self._part_count += 1
            parts.append({"type": f"{kind}-start", "id": self._open_id})
        parts.append({"type": f"{kind}-delta", "id": self._open_id, "delta": text})
        return parts

    def _close(self) -> list[Part]:
        if self._open is None:
            return []
        kind = self._open[0]
        self._open = None
        return [{"type": f"{kind}-end", "id": self._open_id}]

    def _tool_call_chunk(self, block: dict[str, Any]) -> list[Part]:
        parts = self._close()
        key = block.get("index", block.get("id"))
        call = self._tool_calls.get(key)
        if call is None:
            call = _ToolCall(block.get("id") or "", block.get("name") or "")
            self._tool_calls[key] = call
            parts.append(self._tool_input_start(call))
        if block.get("args"):
            call.args += block["args"]
            parts.append(
                {
                    "type": "tool-input-delta",
                    "toolCallId": call.id,
                    "inputTextDelta": block["args"],
                }
            )
        return parts

    @staticmethod
    def _tool_input_start(call: _ToolCall) -> Part:
        return {
            "type": "tool-input-start",
            "toolCallId": call.id,
            "toolName": call.name,
            "dynamic": True,
        }

    def _end_step(self) -> list[Part]:
        if self._step_id is None:
            return []
        parts = self._close()
        for call in self._tool_calls.values():
            tool_input: Any = call.input
            if tool_input is None:
                tool_input = json.loads(call.args) if call.args else {}
            parts.append(
                {
                    "type": "tool-input-available",
                    "toolCallId": call.id,
                    "toolName": call.name,
                    "input": tool_input,
                    "dynamic": True,
                }
            )
        self._tool_calls = {}
        self._step_id = None
        parts.append({"type": "finish-step"})
        return parts

    @staticmethod
    def _tool_result(message: ToolMessage) -> list[Part]:
        if message.status == "error":
            return [
                {
                    "type": "tool-output-error",
                    "toolCallId": message.tool_call_id,
                    "errorText": message.text,
                    "dynamic": True,
                }
            ]
        return [
            {
                "type": "tool-output-available",
                "toolCallId": message.tool_call_id,
                "output": message.content,
                "dynamic": True,
            }
        ]
