from typing import Annotated, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AssistantState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    summary: str
    execution_id: str
    execution_status: str
    started_at: str
    finished_at: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    estimated_cost: str | None
    sources: list[dict[str, object]]
