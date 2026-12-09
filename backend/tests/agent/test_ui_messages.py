from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.ui_messages import to_ui_messages


def test_assistant_turn_with_tools_is_one_message() -> None:
    messages = [
        SystemMessage("Be brief.", id="s1"),
        HumanMessage("Weather in Kyiv?", id="u1"),
        AIMessage(
            "",
            id="a1",
            tool_calls=[{"id": "c1", "name": "weather", "args": {"city": "Kyiv"}}],
        ),
        ToolMessage("3°C", tool_call_id="c1", id="t1"),
        AIMessage("It's 3°C.", id="a2"),
    ]

    ui = [m.model_dump() for m in to_ui_messages(messages)]

    assert ui == [
        {
            "id": "s1",
            "role": "system",
            "parts": [{"type": "text", "text": "Be brief.", "state": "done"}],
        },
        {
            "id": "u1",
            "role": "user",
            "parts": [{"type": "text", "text": "Weather in Kyiv?", "state": "done"}],
        },
        {
            # First AI message's id: the id the run streams under.
            "id": "a1",
            "role": "assistant",
            "parts": [
                {"type": "step-start"},
                {
                    "type": "dynamic-tool",
                    "toolName": "weather",
                    "toolCallId": "c1",
                    "state": "output-available",
                    "input": {"city": "Kyiv"},
                    "output": "3°C",
                },
                {"type": "step-start"},
                {"type": "text", "text": "It's 3°C.", "state": "done"},
            ],
        },
    ]


def test_tool_error_and_pending_call() -> None:
    messages = [
        HumanMessage("Go", id="u1"),
        AIMessage(
            "",
            id="a1",
            tool_calls=[
                {"id": "c1", "name": "fails", "args": {}},
                {"id": "c2", "name": "pending", "args": {}},
            ],
        ),
        ToolMessage("boom", tool_call_id="c1", status="error", id="t1"),
    ]

    parts = to_ui_messages(messages)[1].parts

    assert parts[1]["state"] == "output-error"
    assert parts[1]["errorText"] == "boom"
    assert parts[2]["state"] == "input-available"
    assert "output" not in parts[2]


def test_reasoning_and_text_blocks() -> None:
    ai = AIMessage(
        [
            {"type": "reasoning", "reasoning": "Think."},
            {"type": "text", "text": "Answer."},
        ],
        id="a1",
    )

    assert to_ui_messages([ai])[0].parts == [
        {"type": "step-start"},
        {"type": "reasoning", "text": "Think.", "state": "done"},
        {"type": "text", "text": "Answer.", "state": "done"},
    ]
