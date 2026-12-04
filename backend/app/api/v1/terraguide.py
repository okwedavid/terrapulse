"""TerraGuide: grounded environmental assistant with citations and safe refusal."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import audit, current_user, general_limiter, optional_user
from app.db.models import Conversation, ConversationMessage, User
from app.db.session import get_db
from app.services import rag

router = APIRouter(prefix="/terraguide", tags=["terraguide"])


class AskRequest(BaseModel):
    question: str = Field(min_length=4, max_length=1000)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    conversation_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=10)


@router.post("/ask", dependencies=[Depends(general_limiter)],
             summary="Ask a grounded question (answers cite their evidence)")
def ask(payload: AskRequest, request: Request, user: User | None = Depends(optional_user),
        db: Session = Depends(get_db)):
    """Every answer is built from retrieved evidence. When evidence is insufficient the
    assistant refuses instead of guessing."""
    result = rag.answer(db, payload.question, lat=payload.latitude, lon=payload.longitude,
                        top_k=payload.top_k)

    conv_id = payload.conversation_id
    if user is not None:
        conv = db.get(Conversation, conv_id) if conv_id else None
        if conv is None or conv.user_id != user.id:
            conv = Conversation(user_id=user.id, title=payload.question[:120],
                                context_location=({"latitude": payload.latitude,
                                                   "longitude": payload.longitude}
                                                  if payload.latitude is not None else None))
            db.add(conv)
            db.flush()
        db.add(ConversationMessage(conversation_id=conv.id, role="user", content=payload.question))
        db.add(ConversationMessage(
            conversation_id=conv.id, role="assistant", content=result["answer"],
            citations=result.get("citations"), retrieved=result.get("evidence"),
            grounded=result.get("grounded"), latency_ms=result.get("latency_ms"),
            provider=result.get("provider")))
        conv.message_count = (conv.message_count or 0) + 2
        db.flush()
        result["conversation_id"] = conv.id
        audit(db, action="terraguide.ask", actor_id=user.id, entity="conversation",
              entity_id=conv.id, request=request,
              detail={"grounded": result.get("grounded"), "refused": result.get("refused")})
        db.commit()
    return result


@router.get("/conversations", summary="My TerraGuide conversations")
def list_conversations(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Conversation).where(Conversation.user_id == user.id)
                      .order_by(Conversation.updated_at.desc()).limit(50)).scalars().all()
    return [{"id": c.id, "title": c.title, "message_count": c.message_count,
             "created_at": c.created_at} for c in rows]


@router.get("/conversations/{conversation_id}", summary="Conversation transcript")
def get_conversation(conversation_id: str, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Conversation not found")
    msgs = db.execute(select(ConversationMessage)
                      .where(ConversationMessage.conversation_id == conv.id)
                      .order_by(ConversationMessage.created_at)).scalars().all()
    return {
        "id": conv.id, "title": conv.title,
        "messages": [{"role": m.role, "content": m.content, "citations": m.citations,
                      "grounded": m.grounded, "created_at": m.created_at} for m in msgs],
    }


@router.get("/corpus", summary="What TerraGuide can answer from")
def corpus(db: Session = Depends(get_db)):
    from app.db.models import KnowledgeChunk, KnowledgeDocument

    docs = db.execute(select(KnowledgeDocument)).scalars().all()
    total = db.execute(select(KnowledgeChunk)).scalars().all()
    return {
        "documents": [{"slug": d.slug, "title": d.title, "publisher": d.publisher,
                       "chunks": d.chunk_count, "licence": d.licence} for d in docs],
        "total_chunks": len(total),
        "note": ("TerraGuide answers only from these documents plus live TerraPulse data. "
                 "It will refuse rather than speculate."),
    }


@router.post("/admin/reingest", summary="Re-ingest knowledge documents (admin only)")
def reingest(db: Session = Depends(get_db), _admin=Depends(__import__("app.api.deps", fromlist=["require_admin"]).require_admin)):
    return rag.ingest_documents(db)
