"""Convert LangChain messages to AI SDK UIMessages, the shape useChat renders."""

from collections.abc import Sequence
from typing import Any, Literal, cast

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from pydantic import BaseModel


class UIMessage(BaseModel):
    id: str
    role: Literal["system", "user", "assistant"]
    parts: list[dict[str, Any]]


def to_ui_messages(messages: Sequence[BaseMessage]) -> list[UIMessage]:
    """
    One UIMessage per user turn and per assistant turn.

    An assistant turn (AI message, tool results, next AI message, ...) becomes a
    single UIMessage with the first AI message's id, the way useChat builds it
    while streaming. Tool results are folded into their tool-call part.
    """
    result: list[UIMessage] = []
    for message in messages:
        if isinstance(message, HumanMessage):
            result.append(_ui(message, "user"))
        elif isinstance(message, SystemMessage):
            result.append(_ui(message, "system"))
        elif isinstance(message, AIMessage):
            last = result[-1] if result else None
            if last is None or last.role != "assistant":
                last = UIMessage(id=_id(message), role="assistant", parts=[])
                result.append(last)
            last.parts.append({"type": "step-start"})
            last.parts.extend(_parts(message))
        elif isinstance(message, ToolMessage):
            _apply_tool_result(result, message)
    return result


def to_human_message(message: UIMessage) -> HumanMessage:
    """A user UIMessage as a LangChain message with the same id.

    Only text parts are supported; ValueError otherwise.
    """
    if message.role != "user":
        raise ValueError("Expected a user message")
    # The id becomes the thread message's id; reading the chat needs one.
    if not message.id.strip():
        raise ValueError("Message id is empty")
    texts: list[str] = []
    for part in message.parts:
        if part.get("type") != "text" or not isinstance(part.get("text"), str):
            raise ValueError("Only text parts are supported")
        texts.append(part["text"])
    if not "".join(texts).strip():
        raise ValueError("Message is empty")
    return HumanMessage(
        [{"type": "text", "text": text} for text in texts], id=message.id
    )


def _id(message: BaseMessage) -> str:
    # LangChain assigns ids on creation; this only narrows the type.
    if not message.id:
        raise ValueError(f"{message.type} message has no id")
    return message.id


def _ui(
    message: BaseMessage, role: Literal["system", "user", "assistant"]
) -> UIMessage:
    return UIMessage(id=_id(message), role=role, parts=_parts(message))


def _parts(message: BaseMessage) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for raw in message.content_blocks:
        block = cast(dict[str, Any], raw)
        kind = block["type"]
        if kind == "text" and block.get("text"):
            parts.append({"type": "text", "text": block["text"], "state": "done"})
        elif kind == "reasoning" and block.get("reasoning"):
            parts.append(
                {"type": "reasoning", "text": block["reasoning"], "state": "done"}
            )
        elif kind == "tool_call":
            parts.append(
                {
                    "type": "dynamic-tool",
                    "toolName": block["name"],
                    "toolCallId": block["id"],
                    "state": "input-available",
                    "input": block["args"],
                }
            )
        # Other blocks (images, files, ...) are not mapped yet.
    return parts


def _apply_tool_result(result: list[UIMessage], message: ToolMessage) -> None:
    if not result or result[-1].role != "assistant":
        return
    for part in result[-1].parts:
        if part.get("toolCallId") != message.tool_call_id:
            continue
        if message.status == "error":
            part["state"] = "output-error"
            part["errorText"] = message.text
        else:
            part["state"] = "output-available"
            part["output"] = message.content
        return
