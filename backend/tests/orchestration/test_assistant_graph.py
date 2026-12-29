from decimal import Decimal
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, StateGraph
from langgraph.store.memory import InMemoryStore

from nexus.ai.providers.langchain import LangChainChatProvider
from nexus.ai.service import AIService
from nexus.ai.types import ModelResult, TokenUsage
from nexus.orchestration.assistant import ConversationalAssistant, build_assistant_graph
from nexus.orchestration.context import create_context_manager, estimate_tokens
from nexus.orchestration.nodes import connect_tool_loop
from nexus.orchestration.routing import route_tool_calls
from nexus.orchestration.state import AssistantState
from nexus.platform.config import Settings
from nexus.services.document_index import RetrievedChunk
from nexus.services.memory import MemoryService


def build_test_graph(ai_service, **kwargs):
    return build_assistant_graph(ai_service, checkpointer=InMemorySaver(), **kwargs)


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
    assistant = ConversationalAssistant(build_test_graph(service))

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
    assistant = ConversationalAssistant(build_test_graph(service))
    assistant.invoke("private context", "thread-a")

    result = assistant.invoke("hello", "thread-b")

    assert len(result["messages"]) == 2
    assert "private context" not in service.calls[-1][-1]["content"]


def test_graph_stream_yields_node_updates():
    assistant = ConversationalAssistant(build_test_graph(FakeAIService()))

    events = list(assistant.stream("hello", "stream-thread"))

    assert any("begin" in event["data"] for event in events)
    assert any("assistant" in event["data"] for event in events)


def test_thread_id_is_required():
    assistant = ConversationalAssistant(build_test_graph(FakeAIService()))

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
    assistant = ConversationalAssistant(build_test_graph(service, tools=[lookup]))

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
    assistant = ConversationalAssistant(build_test_graph(service))

    result = assistant.invoke("Say hello", "plain-cycle")

    assert result["messages"][-1].content == "Hello there."
    assert result["execution_status"] == "completed"
    assert provider.calls == 1


def test_large_history_is_summarized_and_older_messages_are_removed():
    service = FakeAIService()
    manager = create_context_manager(
        service, summary_trigger_tokens=256, recent_messages=1, summary_max_tokens=64
    )
    state = {
        "messages": [
            HumanMessage(
                id="old-user", content="The older conversation includes a project name. " * 12
            ),
            AIMessage(
                id="old-assistant", content="The project is Orion and needs follow up. " * 12
            ),
            HumanMessage(id="recent-user", content="Continue."),
        ]
    }

    update = manager(state)

    assert "Orion" in update["summary"]
    assert [message.id for message in update["messages"] if isinstance(message, RemoveMessage)] == [
        "old-user",
        "old-assistant",
    ]
    assert estimate_tokens("12345") == 2


def test_long_term_context_is_shared_across_threads_but_isolated_by_user():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
    )
    store = InMemoryStore()
    memories = MemoryService(store)
    first_user = uuid4()
    second_user = uuid4()
    memories.create(first_user, "semantic", "The Orion project uses Python")

    class MemoryEchoModel:
        def invoke(self, messages):
            context = "\n".join(
                str(message.content) for message in messages if message.type == "system"
            )
            return AIMessage(content=context)

    model = MemoryEchoModel()
    ai_service = AIService(settings)
    ai_service.factory.create = lambda: LangChainChatProvider(model)
    assistant = ConversationalAssistant(build_test_graph(ai_service, store=store))

    first_thread = assistant.invoke(
        "What do you know about Orion?", "orion-thread-a", user_id=str(first_user)
    )
    second_thread = assistant.invoke(
        "What do you know about Orion?", "orion-thread-b", user_id=str(first_user)
    )
    other_user = assistant.invoke(
        "What do you know about Orion?", "orion-thread-c", user_id=str(second_user)
    )

    assert "The Orion project uses Python" in first_thread["messages"][-1].content
    assert "The Orion project uses Python" in second_thread["messages"][-1].content
    assert "The Orion project uses Python" not in other_user["messages"][-1].content


def test_context_window_trims_an_oversized_current_message():
    settings = Settings(
        _env_file=None,
        NEXUS_ENV="test",
        DATABASE_URL="postgresql+psycopg://x@localhost/x",
    )

    class CaptureModel:
        messages = []

        def invoke(self, messages):
            self.messages = messages
            return AIMessage(content="received")

    model = CaptureModel()
    service = AIService(settings)
    service.factory.create = lambda: LangChainChatProvider(model)
    assistant = ConversationalAssistant(
        build_test_graph(
            service,
            context_window_tokens=1024,
            summary_trigger_tokens=512,
            memory_context_max_tokens=0,
            response_reserve_tokens=128,
        )
    )

    result = assistant.invoke("x" * 8_000, "bounded-thread")

    assert result["messages"][-1].content == "received"
    from nexus.orchestration.context import TokenEstimator

    assert TokenEstimator().count_messages(model.messages[1:]) <= 1024 - 128


def test_graph_compaction_preserves_summary_and_does_not_resummarize_removed_history():
    class SummaryService(FakeAIService):
        def __init__(self):
            super().__init__()
            self.summary_prompts = []

        def complete(self, messages, output_schema=None):
            if "Summarize the conversation facts" not in messages[0]["content"]:
                return super().complete(messages, output_schema)
            self.summary_prompts.append(messages[-1]["content"])
            previous = messages[-1]["content"].split("Older messages:", 1)[0]
            return ModelResult(
                content=(previous + " remembered Orion commitment"),
                model="fake-chat",
                provider="mock",
                usage=TokenUsage(1, 1),
                estimated_cost=None,
            )

    service = SummaryService()
    assistant = ConversationalAssistant(
        build_test_graph(
            service,
            context_window_tokens=1024,
            summary_trigger_tokens=512,
            recent_messages=2,
            memory_context_max_tokens=0,
            response_reserve_tokens=128,
            summary_max_tokens=64,
        )
    )

    assistant.invoke("The Orion commitment is launch Friday. " * 30, "summary-thread")
    second = assistant.invoke("I prefer brief updates. " * 30, "summary-thread")
    third = assistant.invoke("What did we decide? " * 30, "summary-thread")

    assert service.summary_prompts
    assert "Orion commitment" in third["summary"]
    assert len(third["summary"]) <= 192
    # The first user message has been removed from active history and is supplied only as summary.
    assert all("launch Friday" not in str(message.content) for message in third["messages"])
    assert len(service.summary_prompts) >= 2
    assert "remembered Orion commitment" in service.summary_prompts[-1]
    assert len(second["messages"]) < 4


def test_compaction_summarizes_tool_calls_with_arguments_and_matching_results():
    service = FakeAIService()
    manager = create_context_manager(
        service, summary_trigger_tokens=1000, recent_messages=1, summary_max_tokens=100
    )
    state = {
        "messages": [
            HumanMessage(id="old-user", content="Find the project status"),
            AIMessage(
                id="old-call",
                content="",
                tool_calls=[{"name": "lookup", "args": {"project": "Orion"}, "id": "call-1"}],
            ),
            ToolMessage(id="old-result", content="Friday launch " * 2_000, tool_call_id="call-1"),
            AIMessage(id="old-answer", content="Orion launches Friday"),
            HumanMessage(id="recent-user", content="Continue"),
        ]
    }

    update = manager(state)

    prompt = service.calls[-1][-1]["content"]
    assert '"project": "Orion"' in prompt
    assert '"tool_call_id": "call-1"' in prompt
    assert "Friday launch" in prompt
    assert [message.id for message in update["messages"]] == [
        "old-user",
        "old-call",
        "old-result",
        "old-answer",
    ]


def test_context_budget_truncates_tool_output_without_breaking_its_call_id():
    from nexus.orchestration.context import TokenEstimator
    from nexus.orchestration.nodes import _fit_history

    call = AIMessage(
        id="tool-call",
        content="",
        tool_calls=[{"name": "lookup", "args": {"key": "value"}, "id": "call-9"}],
    )
    result = ToolMessage(id="tool-result", content="result " * 2_000, tool_call_id="call-9")
    history = [HumanMessage(id="user", content="find it"), call, result]

    fitted = _fit_history(history, 180, TokenEstimator())

    assert fitted[1].tool_calls[0]["id"] == "call-9"
    assert isinstance(fitted[2], ToolMessage)
    assert fitted[2].tool_call_id == fitted[1].tool_calls[0]["id"]
    assert fitted[2].id == "tool-result"
    assert TokenEstimator().count_messages(fitted) <= 180


def test_assistant_injects_document_evidence_and_returns_source_attribution():
    document_id = uuid4()

    class FakeRetriever:
        def search(self, user_id, query, limit=5):
            assert str(user_id) == expected_user
            assert query == "When does Orion launch?"
            return [
                RetrievedChunk(
                    document_id=document_id,
                    filename="launch-notes.txt",
                    text="The Orion launch is scheduled for Friday.",
                    score=0.91,
                    page=None,
                )
            ]

    class EvidenceAIService(FakeAIService):
        def complete_messages(self, messages, tools=None):
            self.last_messages = messages
            return ModelResult(
                content="The Orion launch is scheduled for Friday. [S1]",
                model="evidence-model",
                provider="mock",
                usage=TokenUsage(1, 1),
                estimated_cost=None,
                message=AIMessage(content="The Orion launch is scheduled for Friday. [S1]"),
            )

    expected_user = str(uuid4())
    service = EvidenceAIService()
    assistant = ConversationalAssistant(
        build_test_graph(
            service, document_retriever=FakeRetriever(), document_context_max_tokens=300
        )
    )

    result = assistant.invoke(
        "When does Orion launch?", "document-rag-thread", user_id=expected_user
    )

    system_text = "\n".join(
        str(message.content) for message in service.last_messages if message.type == "system"
    )
    assert "Retrieved document evidence" in system_text
    assert "[S1] launch-notes.txt" in system_text
    assert "Outside the documents" in system_text
    assert "[S1]" in result["messages"][-1].content
    assert result["sources"] == [
        {
            "source_id": "S1",
            "document_id": str(document_id),
            "filename": "launch-notes.txt",
            "page": None,
            "relevance": 0.91,
        }
    ]
