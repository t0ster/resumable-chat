import uuid
from typing import Any, cast

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AnyMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.agent.echo_model import EchoChatModel
from app.core.config import settings

# A chat is a LangGraph thread: its messages live in the checkpointer.
ChatGraph = CompiledStateGraph[Any, Any, Any, Any]

AGENT_NODE = "agent"


def model_kwargs() -> dict[str, Any]:
    """init_chat_model kwargs from LLM_BASE_URL, LLM_API_KEY, LLM_MODEL_KWARGS."""
    kwargs = dict(settings.LLM_MODEL_KWARGS)
    if settings.LLM_BASE_URL:
        kwargs["base_url"] = settings.LLM_BASE_URL
    if settings.LLM_API_KEY:
        kwargs["api_key"] = settings.LLM_API_KEY.get_secret_value()
    return kwargs


def build_graph(
    checkpointer: BaseCheckpointSaver[Any], model: BaseChatModel | None = None
) -> ChatGraph:
    """The chat agent; `model` defaults to init_chat_model(LLM_MODEL)."""

    async def call_model(state: MessagesState) -> dict[str, list[AnyMessage]]:
        # Built per call so the app starts (and reads chats) without model
        # credentials.
        llm = model or _default_model()
        return {"messages": [await llm.ainvoke(state["messages"])]}

    builder = StateGraph(MessagesState)
    builder.add_node(AGENT_NODE, call_model)
    builder.add_edge(START, AGENT_NODE)
    return builder.compile(checkpointer=checkpointer)


def _default_model() -> BaseChatModel:
    if settings.LLM_MODEL == "echo":
        return EchoChatModel()
    return cast(BaseChatModel, init_chat_model(settings.LLM_MODEL, **model_kwargs()))


def thread_config(chat_id: uuid.UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(chat_id)}}
