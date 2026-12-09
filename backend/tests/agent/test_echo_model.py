import pytest
from langchain_core.messages import HumanMessage

from app.agent.echo_model import EchoChatModel
from app.agent.ui_stream import UIMessageStream


async def stream_parts(text: str, message_id: str) -> list[dict[str, object]]:
    stream = UIMessageStream()
    model = EchoChatModel(delay=0)
    parts: list[dict[str, object]] = []
    async for chunk in model.astream([HumanMessage(text, id=message_id)]):
        parts += stream.feed(chunk)
    return [*parts, *stream.finish()]


def joined(parts: list[dict[str, object]], kind: str) -> str:
    return "".join(str(p["delta"]) for p in parts if p["type"] == f"{kind}-delta")


async def test_echoes_in_chunks() -> None:
    parts = await stream_parts("Hi there", "u1")

    assert joined(parts, "text") == "Echo: Hi there"
    assert sum(p["type"] == "text-delta" for p in parts) == 3
    assert joined(parts, "reasoning") == ""


async def test_think_streams_reasoning_first() -> None:
    parts = await stream_parts("[think] Hi", "u2")

    assert joined(parts, "reasoning") == "Thinking about: [think] Hi"
    assert joined(parts, "text") == "Echo: [think] Hi"
    types = [p["type"] for p in parts]
    assert types.index("reasoning-end") < types.index("text-start")


async def test_fail_once_fails_only_the_first_time() -> None:
    with pytest.raises(RuntimeError):
        await stream_parts("[fail-once] Hi", "u3")

    parts = await stream_parts("[fail-once] Hi", "u3")
    assert joined(parts, "text") == "Echo: [fail-once] Hi"
