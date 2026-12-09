import asyncio
from collections.abc import AsyncIterator, Iterator
from typing import Any

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.chat_models import agenerate_from_stream
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from pydantic import ConfigDict


class ScriptedChatModel(BaseChatModel):
    """Streams the given chunks, one list per call.

    An Exception in the list is raised at that point. If `gate` is set, the
    model waits for it after the first chunk.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    # list[list[AIMessageChunk | Exception]], unvalidated (pydantic would try
    # to build an AIMessageChunk from an Exception).
    replies: list[list[Any]]
    gate: asyncio.Event | None = None
    calls: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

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
        self.calls.append(messages)
        for i, chunk in enumerate(self.replies[len(self.calls) - 1]):
            if i == 1 and self.gate is not None:
                await self.gate.wait()
            if isinstance(chunk, Exception):
                raise chunk
            # A copy: core sets ids on the chunks it is given.
            yield ChatGenerationChunk(message=chunk.model_copy())
