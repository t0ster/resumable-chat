from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage

from app.agent.ui_stream import UIMessageStream


def test_tool_call_turn() -> None:
    """AI (tool call) -> tool result -> AI: one message, two steps."""
    stream = UIMessageStream()
    parts = [
        *stream.feed(HumanMessage("Weather?", id="u1")),
        *stream.feed(
            AIMessageChunk(
                content="",
                id="a1",
                tool_call_chunks=[
                    {"name": "weather", "args": '{"city"', "id": "t1", "index": 0}
                ],
            )
        ),
        *stream.feed(
            AIMessageChunk(
                content="",
                id="a1",
                tool_call_chunks=[
                    {"name": None, "args": ': "Kyiv"}', "id": None, "index": 0}
                ],
            )
        ),
        *stream.feed(ToolMessage("Sunny", tool_call_id="t1")),
        *stream.feed(AIMessageChunk(content="It is sunny.", id="a2")),
        *stream.finish(),
    ]

    assert stream.message_id == "a1"
    assert parts == [
        {"type": "start", "messageId": "a1"},
        {"type": "start-step"},
        {
            "type": "tool-input-start",
            "toolCallId": "t1",
            "toolName": "weather",
            "dynamic": True,
        },
        {"type": "tool-input-delta", "toolCallId": "t1", "inputTextDelta": '{"city"'},
        {"type": "tool-input-delta", "toolCallId": "t1", "inputTextDelta": ': "Kyiv"}'},
        {
            "type": "tool-input-available",
            "toolCallId": "t1",
            "toolName": "weather",
            "input": {"city": "Kyiv"},
            "dynamic": True,
        },
        {"type": "finish-step"},
        {
            "type": "tool-output-available",
            "toolCallId": "t1",
            "output": "Sunny",
            "dynamic": True,
        },
        {"type": "start-step"},
        {"type": "text-start", "id": "0"},
        {"type": "text-delta", "id": "0", "delta": "It is sunny."},
        {"type": "text-end", "id": "0"},
        {"type": "finish-step"},
        {"type": "finish", "finishReason": "stop"},
    ]


def test_whole_message_and_tool_error() -> None:
    """A model that does not stream yields whole messages."""
    stream = UIMessageStream()
    parts = [
        *stream.feed(
            AIMessage(
                "Checking.",
                id="a1",
                tool_calls=[{"name": "weather", "args": {"city": "Kyiv"}, "id": "t1"}],
            )
        ),
        *stream.feed(ToolMessage("boom", tool_call_id="t1", status="error")),
        *stream.finish(),
    ]

    assert parts == [
        {"type": "start", "messageId": "a1"},
        {"type": "start-step"},
        {"type": "text-start", "id": "0"},
        {"type": "text-delta", "id": "0", "delta": "Checking."},
        {"type": "text-end", "id": "0"},
        {
            "type": "tool-input-start",
            "toolCallId": "t1",
            "toolName": "weather",
            "dynamic": True,
        },
        {
            "type": "tool-input-available",
            "toolCallId": "t1",
            "toolName": "weather",
            "input": {"city": "Kyiv"},
            "dynamic": True,
        },
        {"type": "finish-step"},
        {
            "type": "tool-output-error",
            "toolCallId": "t1",
            "errorText": "boom",
            "dynamic": True,
        },
        {"type": "finish", "finishReason": "stop"},
    ]


def test_error_before_any_token() -> None:
    assert UIMessageStream().error() == [
        {"type": "start"},
        {"type": "error", "errorText": "An error occurred."},
    ]


def test_feed_event_decodes_stored_events() -> None:
    """Run events as stored in Redis: serialized messages, then error and end."""
    stream = UIMessageStream()
    events = [
        ("metadata", {"run_id": "r1"}),
        ("messages", [HumanMessage("Hi", id="u1").model_dump(), {}]),
        ("messages", [AIMessageChunk(content="Hel", id="a1").model_dump(), {}]),
        ("error", {"error": "RunError", "message": "An error occurred."}),
        ("end", None),
    ]

    parts = [part for event, data in events for part in stream.feed_event(event, data)]

    assert parts == [
        {"type": "start", "messageId": "a1"},
        {"type": "start-step"},
        {"type": "text-start", "id": "0"},
        {"type": "text-delta", "id": "0", "delta": "Hel"},
        {"type": "error", "errorText": "An error occurred."},
    ]
