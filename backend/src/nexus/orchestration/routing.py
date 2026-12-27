from typing import Literal

from langchain_core.messages import AIMessage
from langgraph.graph import END

from nexus.orchestration.state import AssistantState


def route_tool_calls(state: AssistantState) -> Literal["tools", "__end__"]:
    """Route an assistant tool call to ToolNode; ordinary replies end the graph."""
    messages = state.get("messages", [])
    if messages and isinstance(messages[-1], AIMessage) and messages[-1].tool_calls:
        return "tools"
    return END
