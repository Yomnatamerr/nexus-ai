import logging
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from langchain_core.messages import HumanMessage
from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.store.base import BaseStore

from nexus.ai.service import AIService
from nexus.orchestration.context import AssistantContext, TokenEstimator, create_context_manager
from nexus.orchestration.nodes import connect_tool_loop, create_assistant_node
from nexus.orchestration.state import AssistantState
from nexus.services.document_index import DocumentRetriever

logger = logging.getLogger("nexus.orchestration")


def build_assistant_graph(
    ai_service: AIService,
    checkpointer: BaseCheckpointSaver,
    tools: Sequence[BaseTool] | None = None,
    store: BaseStore | None = None,
    semantic_search: bool = False,
    context_window_tokens: int = 8192,
    summary_trigger_tokens: int = 6000,
    recent_messages: int = 8,
    memory_context_max_tokens: int = 1000,
    response_reserve_tokens: int = 1024,
    summary_max_tokens: int = 768,
    document_retriever: DocumentRetriever | None = None,
    document_context_max_tokens: int = 2000,
):
    """Build and compile the single-assistant graph with injectable thread persistence."""
    builder = StateGraph(AssistantState, context_schema=AssistantContext)

    def begin(state: AssistantState) -> dict[str, str]:
        return {
            "execution_id": state.get("execution_id") or str(uuid4()),
            "execution_status": "running",
            "started_at": datetime.now(UTC).isoformat(),
        }

    builder.add_node("begin", begin)
    provider = getattr(ai_service, "settings", None)
    estimator = TokenEstimator(
        getattr(provider, "llm_provider", ""), getattr(provider, "llm_model", "")
    )
    builder.add_node(
        "context",
        create_context_manager(
            ai_service,
            summary_trigger_tokens=min(
                summary_trigger_tokens,
                max(256, context_window_tokens - memory_context_max_tokens - 1000),
            ),
            recent_messages=recent_messages,
            summary_max_tokens=summary_max_tokens,
            estimator=estimator,
        ),
    )
    builder.add_node(
        "assistant",
        create_assistant_node(
            ai_service,
            tools,
            memory_context_max_chars=memory_context_max_tokens * 4,
            semantic_search=semantic_search,
            context_window_tokens=context_window_tokens,
            response_reserve_tokens=response_reserve_tokens,
            estimator=estimator,
            document_retriever=document_retriever,
            document_context_max_tokens=document_context_max_tokens,
        ),
    )
    builder.add_edge(START, "begin")
    builder.add_conditional_edges("begin", _route_input, {"context": "context", END: END})
    builder.add_edge("context", "assistant")
    if tools:
        connect_tool_loop(builder, tools)
    else:
        builder.add_edge("assistant", END)
    return builder.compile(checkpointer=checkpointer, store=store)


class ConversationalAssistant:
    """Thread-scoped execution wrapper. Authorization of thread IDs belongs to its caller."""

    def __init__(self, graph):
        self.graph = graph

    def invoke(
        self,
        user_message: str,
        thread_id: str,
        *,
        user_id: str | None = None,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        config = _thread_config(thread_id)
        context = _run_context(user_id, conversation_id)
        try:
            state = self.graph.invoke(
                {"messages": [HumanMessage(content=user_message)], "execution_id": str(uuid4())},
                config,
                context=context,
            )
            logger.info("Assistant graph completed", extra={"execution_id": state["execution_id"]})
            return state
        except Exception:
            logger.error("Assistant graph failed", extra={"error_type": "graph_execution_error"})
            raise

    def stream(
        self,
        user_message: str,
        thread_id: str,
        *,
        user_id: str | None = None,
        conversation_id: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield LangGraph v2 updates; provider nodes emit when their completion is ready."""
        input_state = {
            "messages": [HumanMessage(content=user_message)],
            "execution_id": str(uuid4()),
        }
        yield from self.graph.stream(
            input_state,
            _thread_config(thread_id),
            context=_run_context(user_id, conversation_id),
            stream_mode="updates",
            version="v2",
        )


def _thread_config(thread_id: str) -> dict[str, dict[str, str]]:
    if not thread_id or not thread_id.strip():
        raise ValueError("thread_id is required for conversational graph execution")
    return {"configurable": {"thread_id": thread_id}}


def _route_input(state: AssistantState) -> str:
    return "context" if state.get("messages") else END


def _run_context(user_id: str | None, conversation_id: str | None) -> AssistantContext:
    context: AssistantContext = {}
    if user_id is not None:
        context["user_id"] = user_id
    if conversation_id is not None:
        context["conversation_id"] = conversation_id
    return context
