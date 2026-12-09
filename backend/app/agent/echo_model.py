import asyncio
import re
from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.chat_models import agenerate_from_stream
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult

THINK = "[think]"
FAIL_ONCE = "[fail-once]"

# Message ids [fail-once] has failed on. Module-level: the graph builds a
# model per call.
_failed_ids: set[str] = set()


class EchoChatModel(BaseChatModel):
    """Fake model for e2e tests (LLM_MODEL=echo).

    Streams "Echo: <last message text>" word by word, `delay` seconds apart.
    In the message text, `[think]` streams a reasoning block first, and
    `[fail-once]` raises the first time a message id is seen (so Retry,
    which resends the same id, succeeds).
    """

    delay: float = 0.05

    @property
    def _llm_type(self) -> str:
        return "echo"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        raise NotImplementedError

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return await agenerate_from_stream(self._astream(messages, stop, run_manager))

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        last = messages[-1]
        text = last.text
        if FAIL_ONCE in text and last.id not in _failed_ids:
            _failed_ids.add(str(last.id))
            raise RuntimeError("echo model: [fail-once]")
        if THINK in text:
            for word in _words(f"Thinking about: {text}"):
                await asyncio.sleep(self.delay)
                yield _chunk("reasoning", word, 0)
        for word in _words(f"Echo: {text}"):
            await asyncio.sleep(self.delay)
            yield _chunk("text", word, 1)


def _words(text: str) -> list[str]:
    """Words with their following whitespace, so they join back to `text`."""
    return re.findall(r"\S+\s*", text)


def _chunk(kind: str, text: str, index: int) -> ChatGenerationChunk:
    return ChatGenerationChunk(
        message=AIMessageChunk(content=[{"type": kind, kind: text, "index": index}])
    )
