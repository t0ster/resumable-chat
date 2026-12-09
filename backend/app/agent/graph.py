import uuid
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.messages import AnyMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.core.config import settings

# A chat is a LangGraph thread: its messages live in the checkpointer.
ChatGraph = CompiledStateGraph[Any, Any, Any, Any]

AGENT_NODE = "agent"


async def call_model(state: MessagesState) -> dict[str, list[AnyMessage]]:
    # Built per call so the app starts (and reads chats) without model credentials.
    model = init_chat_model(settings.LLM_MODEL)
    return {"messages": [await model.ainvoke(state["messages"])]}


def build_graph(checkpointer: BaseCheckpointSaver[Any]) -> ChatGraph:
    builder = StateGraph(MessagesState)
    builder.add_node(AGENT_NODE, call_model)
    builder.add_edge(START, AGENT_NODE)
    return builder.compile(checkpointer=checkpointer)


def thread_config(chat_id: uuid.UUID) -> RunnableConfig:
    return {"configurable": {"thread_id": str(chat_id)}}
