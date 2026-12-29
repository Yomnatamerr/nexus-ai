from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from nexus.ai.service import AIService
from nexus.core.dependencies import CurrentUser
from nexus.orchestration.assistant import ConversationalAssistant, build_assistant_graph
from nexus.platform.database import get_session
from nexus.schemas.conversation import (
    ConversationMessageCreate,
    ConversationMessageRead,
    ConversationRead,
)
from nexus.services.conversation import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])
SessionDep = Annotated[Session, Depends(get_session)]


def get_conversation_service(session: SessionDep) -> ConversationService:
    return ConversationService(session)


ConversationServiceDep = Annotated[ConversationService, Depends(get_conversation_service)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ConversationRead)
def create_conversation(service: ConversationServiceDep, current: CurrentUser) -> ConversationRead:
    return ConversationRead.model_validate(service.create(current.user.id))


@router.get("", response_model=list[ConversationRead])
def list_conversations(
    service: ConversationServiceDep,
    current: CurrentUser,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[ConversationRead]:
    return [
        ConversationRead.model_validate(item)
        for item in service.list_owned(current.user.id, offset=offset, limit=limit)
    ]


@router.post("/{conversation_id}/messages", response_model=ConversationMessageRead)
def send_message(
    conversation_id: UUID,
    data: ConversationMessageCreate,
    service: ConversationServiceDep,
    current: CurrentUser,
    request: Request,
) -> ConversationMessageRead:
    conversation = service.get_owned(conversation_id, current.user.id)
    checkpointer = request.app.state.graph_checkpointer
    if checkpointer is None:
        raise HTTPException(status_code=503)
    settings = request.app.state.settings
    graph = build_assistant_graph(
        AIService(settings),
        checkpointer=checkpointer,
        store=request.app.state.memory_store,
        semantic_search=request.app.state.semantic_memory_enabled,
        context_window_tokens=settings.context_window_tokens,
        summary_trigger_tokens=settings.context_summary_trigger_tokens,
        recent_messages=settings.context_recent_messages,
        memory_context_max_tokens=settings.memory_context_max_tokens,
        response_reserve_tokens=settings.context_response_reserve_tokens,
        summary_max_tokens=settings.context_summary_max_tokens,
        document_retriever=request.app.state.document_retriever,
        document_context_max_tokens=settings.rag_context_max_tokens,
    )
    state = ConversationalAssistant(graph).invoke(
        data.message,
        thread_id=str(conversation.thread_id),
        user_id=str(current.user.id),
        conversation_id=str(conversation.id),
    )
    return ConversationMessageRead(
        conversation_id=conversation.id,
        response=str(state["messages"][-1].content),
        execution_id=state["execution_id"],
        model=state["model"],
        sources=state.get("sources", []),
    )
