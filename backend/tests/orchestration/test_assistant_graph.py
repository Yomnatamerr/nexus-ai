from decimal import Decimal

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import START, StateGraph

from nexus.ai.providers.langchain import LangChainChatProvider
from nexus.ai.service import AIService
from nexus.ai.types import ModelResult, TokenUsage
from nexus.orchestration.assistant import ConversationalAssistant, build_assistant_graph
from nexus.orchestration.nodes import connect_tool_loop
from nexus.orchestration.routing import route_tool_calls
from nexus.orchestration.state import AssistantState
from nexus.platform.config import Settings


class FakeAIService:
    def __init__(self):
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages, output_schema=None):
        self.calls.append(messages)
        previous_user_messages = [
            message["content"] for message in messages if message["role"] == "user"
        ]
        answer = f"You told me: {', '.join(previous_user_messages)}"
        return ModelResult(
            content=answer,
            model="fake-chat",
            provider="mock",
            usage=TokenUsage(3, 5),
            estimated_cost=Decimal("0.001"),
        )

    def complete_messages(self, messages, tools=None):
        provider_messages = [
            {
                "role": "user" if isinstance(message, HumanMessage) else "assistant",
                "content": str(message.content),
            }
            for message in messages
            if not isinstance(message, ToolMessage)
        ]
        return self.complete(provider_messages)


def test_conversation_persists_messages_on_same_thread():
    service = FakeAIService()
    assistant = ConversationalAssistant(build_assistant_graph(service))

    first = assistant.invoke("My name is Mira", "conversation-1")
    second = assistant.invoke("What is my name?", "conversation-1")

    assert first["messages"][-1].content == "You told me: My name is Mira"
    assert second["messages"][-1].content == "You told me: My name is Mira, What is my name?"
    assert len(second["messages"]) == 4
    assert second["execution_status"] == "completed"
    assert second["started_at"] <= second["finished_at"]
    assert second["provider"] == "mock"
    assert second["model"] == "fake-chat"
    assert second["input_tokens"] == 3
    assert second["output_tokens"] == 5
    assert second["estimated_cost"] == "0.001"
    assert first["execution_id"] != second["execution_id"]


def test_other_threads_do_not_share_checkpoint_state():
    service = FakeAIService()
    assistant = ConversationalAssistant(build_assistant_graph(service))
    assistant.invoke("private context", "thread-a")

    result = assistant.invoke("hello", "thread-b")

    assert len(result["messages"]) == 2
    assert "private context" not in service.calls[-1][-1]["content"]


def test_graph_stream_yields_node_updates():
    assistant = ConversationalAssistant(build_assistant_graph(FakeAIService()))

    events = list(assistant.stream("hello", "stream-thread"))

    assert any("begin" in event["data"] for event in events)
    assert any("assistant" in event["data"] for event in events)


def test_thread_id_is_required():
    assistant = ConversationalAssistant(build_assistant_graph(FakeAIService()))

    try:
        assistant.invoke("hello", " ")
    except ValueError as exc:
        assert "thread_id" in str(exc)
    else:
        raise AssertionError("blank thread ids must be rejected")


def test_conditional_tool_route_detects_tool_calls():
    assert route_tool_calls({"messages": [AIMessage(content="done")]}) == "__end__"
    assert (
        route_tool_calls(
            {
                "messages": [
                    AIMessage(content="", tool_calls=[{"name": "lookup", "args": {}, "id": "1"}])
                ]
            }
        )
        == "tools"
    )


def test_tool_route_ends_for_empty_state():
    assert route_tool_calls({}) == "__end__"


def test_tool_node_executes_then_routes_back_to_assistant():
    @tool
    def lookup(value: str) -> str:
        """Return a deterministic lookup result."""
        return f"found {value}"

    calls = 0

    def assistant_node(state):
        nonlocal calls
        calls += 1
        if calls == 1:
            return {
                "messages": [
                    AIMessage(
                        content="",
                        tool_calls=[{"name": "lookup", "args": {"value": "item"}, "id": "call-1"}],
                    )
                ]
            }
        assert state["messages"][-1].content == "found item"
        return {"messages": [AIMessage(content="lookup complete")]}

    builder = StateGraph(AssistantState)
    builder.add_node("assistant", assistant_node)
    builder.add_edge(START, "assistant")
    connect_tool_loop(builder, [lookup])
    graph = builder.compile()

    result = graph.invoke({"messages": [HumanMessage(content="find item")]})

    assert result["messages"][-1].content == "lookup complete"
    assert calls == 2


def test_assistant_completes_native_tool_call_cycle_through_provider_port():
    @tool
    def lookup(value: str) -> str:
        """Look up an allowed catalog value."""
        return f"catalog result for {value}"

    class ScriptedChatModel:
        def __init__(self):
            self.calls = []
            self.bound_tools = []

        def bind_tools(self, tools):
            self.bound_tools.append(tools)
            return self

        def invoke(self, messages):
            self.calls.append(messages)
            if len(self.calls) == 1:
                message = AIMessage(
                    content="",
                    tool_calls=[
                        {"name": "lookup", "args": {"value": "cedar"}, "id": "lookup-call-7"}
                    ],
                    response_metadata={"provider_marker": "native-meta"},
                )
            else:
                message = AIMessage(content="The catalog says cedar is available.")
            message.usage_metadata = {"input_tokens": 2, "output_tokens": 3, "total_tokens": 5}
            return message

    settings = Settings(
        _env_file=None, NEXUS_ENV="test", DATABASE_URL="postgresql+psycopg://x@localhost/x"
    )
    service = AIService(settings, sleeper=lambda _: None)
    chat_model = ScriptedChatModel()
    service.factory.create = lambda: LangChainChatProvider(chat_model)
    assistant = ConversationalAssistant(build_assistant_graph(service, tools=[lookup]))

    result = assistant.invoke("Is cedar available?", "tool-cycle")

    assert result["messages"][-1].content == "The catalog says cedar is available."
    assert result["execution_status"] == "completed"
    assert len(chat_model.calls) == 2
    first_messages = chat_model.calls[0]
    assert isinstance(first_messages[-1], HumanMessage)
    assert chat_model.bound_tools == [[lookup], [lookup]]
    second_messages = chat_model.calls[1]
    assert isinstance(second_messages[-2], AIMessage)
    assert second_messages[-2].tool_calls[0]["id"] == "lookup-call-7"
    assert second_messages[-2].response_metadata["provider_marker"] == "native-meta"
    assert isinstance(second_messages[-1], ToolMessage)
    assert second_messages[-1].tool_call_id == "lookup-call-7"
    assert second_messages[-1].content == "catalog result for cedar"


def test_assistant_ordinary_reply_skips_tool_node():
    class PlainChatModel:
        def __init__(self):
            self.calls = 0

        def invoke(self, messages):
            self.calls += 1
            return AIMessage(
                content="Hello there.",
                usage_metadata={"input_tokens": 1, "output_tokens": 2, "total_tokens": 3},
            )

    settings = Settings(
        _env_file=None, NEXUS_ENV="test", DATABASE_URL="postgresql+psycopg://x@localhost/x"
    )
    service = AIService(settings, sleeper=lambda _: None)
    provider = PlainChatModel()
    service.factory.create = lambda: LangChainChatProvider(provider)
    assistant = ConversationalAssistant(build_assistant_graph(service))

    result = assistant.invoke("Say hello", "plain-cycle")

    assert result["messages"][-1].content == "Hello there."
    assert result["execution_status"] == "completed"
    assert provider.calls == 1
