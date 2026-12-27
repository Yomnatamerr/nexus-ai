from collections.abc import Sequence
from datetime import UTC, datetime

from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.prebuilt import ToolNode

from nexus.ai.service import AIService
from nexus.orchestration.state import AssistantState

SYSTEM_PROMPT = "You are NEXUS, a concise and helpful personal assistant."


def create_assistant_node(
    ai_service: AIService,
    tools: Sequence[BaseTool] | None = None,
    system_prompt: str = SYSTEM_PROMPT,
):
    def respond(state: AssistantState) -> dict:
        messages: list[BaseMessage] = [SystemMessage(content=system_prompt)]
        messages.extend(state.get("messages", []))
        result = ai_service.complete_messages(messages, tools=tools)
        response = result.message
        if not isinstance(response, AIMessage):
            response = AIMessage(content=str(result.content))
        tool_request = bool(response.tool_calls)
        update = {
            "messages": [response],
            "execution_status": "running" if tool_request else "completed",
            "provider": result.provider,
            "model": result.model,
            "input_tokens": result.usage.input_tokens,
            "output_tokens": result.usage.output_tokens,
            "estimated_cost": str(result.estimated_cost)
            if result.estimated_cost is not None
            else None,
        }
        if not tool_request:
            update["finished_at"] = datetime.now(UTC).isoformat()
        return update

    return respond


def create_tool_node(tools: Sequence[BaseTool], name: str = "tools") -> ToolNode:
    """Create a reusable LangGraph tool node. Callers authorize each tool independently."""
    return ToolNode(list(tools), name=name, handle_tool_errors=True)


def connect_tool_loop(
    builder, tools: Sequence[BaseTool], assistant_node: str = "assistant", tool_node: str = "tools"
) -> None:
    """Attach conditional assistant/tool routing to a compatible message-state graph."""
    from langgraph.graph import END

    from nexus.orchestration.routing import route_tool_calls

    builder.add_node(tool_node, create_tool_node(tools, tool_node))
    builder.add_conditional_edges(assistant_node, route_tool_calls, {"tools": tool_node, END: END})
    builder.add_edge(tool_node, assistant_node)
