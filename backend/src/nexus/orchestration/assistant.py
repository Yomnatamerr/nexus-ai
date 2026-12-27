import logging
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from nexus.ai.service import AIService
from nexus.orchestration.nodes import connect_tool_loop, create_assistant_node
from nexus.orchestration.state import AssistantState

logger = logging.getLogger("nexus.orchestration")


def build_assistant_graph(
    ai_service: AIService,
    checkpointer: BaseCheckpointSaver | None = None,
    tools: Sequence[BaseTool] | None = None,
):
    """Build and compile the single-assistant graph with injectable thread persistence."""
    builder = StateGraph(AssistantState)

    def begin(state: AssistantState) -> dict[str, str]:
        return {
            "execution_id": state.get("execution_id") or str(uuid4()),
            "execution_status": "running",
            "started_at": datetime.now(UTC).isoformat(),
        }

    builder.add_node("begin", begin)
    builder.add_node("assistant", create_assistant_node(ai_service, tools))
    builder.add_edge(START, "begin")
    builder.add_conditional_edges("begin", _route_input, {"assistant": "assistant", END: END})
    if tools:
        connect_tool_loop(builder, tools)
    else:
        builder.add_edge("assistant", END)
    return builder.compile(
        checkpointer=checkpointer if checkpointer is not None else InMemorySaver()
    )


class ConversationalAssistant:
    """Thread-scoped execution wrapper. Authorization of thread IDs belongs to its caller."""

    def __init__(self, graph):
        self.graph = graph

    def invoke(self, user_message: str, thread_id: str) -> dict[str, Any]:
        config = _thread_config(thread_id)
        try:
            state = self.graph.invoke(
                {"messages": [HumanMessage(content=user_message)], "execution_id": str(uuid4())},
                config,
            )
            logger.info("Assistant graph completed", extra={"execution_id": state["execution_id"]})
            return state
        except Exception:
            logger.error("Assistant graph failed", extra={"error_type": "graph_execution_error"})
            raise

    def stream(self, user_message: str, thread_id: str) -> Iterator[dict[str, Any]]:
        """Yield LangGraph v2 updates; provider nodes emit when their completion is ready."""
        input_state = {
            "messages": [HumanMessage(content=user_message)],
            "execution_id": str(uuid4()),
        }
        yield from self.graph.stream(
            input_state, _thread_config(thread_id), stream_mode="updates", version="v2"
        )


def _thread_config(thread_id: str) -> dict[str, dict[str, str]]:
    if not thread_id or not thread_id.strip():
        raise ValueError("thread_id is required for conversational graph execution")
    return {"configurable": {"thread_id": thread_id}}


def _route_input(state: AssistantState) -> str:
    return "assistant" if state.get("messages") else END
