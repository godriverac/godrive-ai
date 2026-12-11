"""Chat do website (API pública + widget)."""
from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.engine.agent import get_or_create_conversation, handle_message
from app.models import Message
from app.security import RateLimiter
from app.settings_store import feature_enabled

router = APIRouter(prefix="/api/chat", tags=["webchat"])
_limiter = RateLimiter(get_settings().webchat_rate_limit_per_minute)
SESSION_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


class ChatIn(BaseModel):
    session_id: str = Field(min_length=16, max_length=64)
    message: str = Field(min_length=1, max_length=4000)


class ChatOut(BaseModel):
    reply: str | None
    handed_over: bool = False
    actions: list[dict] = []


@router.post("", response_model=ChatOut)
def chat(body: ChatIn, request: Request, db: Session = Depends(get_db)):
    if not feature_enabled(db, "webchat"):
        raise HTTPException(503, "Chat temporariamente indisponível.")
    if not SESSION_RE.match(body.session_id):
        raise HTTPException(400, "Sessão inválida.")
    ip = request.client.host if request.client else "unknown"
    if not (_limiter.allow(ip) and _limiter.allow("s:" + body.session_id)):
        raise HTTPException(429, "Demasiados pedidos. Aguarde um momento.")
    conv = get_or_create_conversation(db, "webchat", body.session_id)
    reply = handle_message(db, conv, body.message)
    return ChatOut(reply=reply.text, handed_over=reply.handed_over, actions=reply.actions)


@router.get("/{session_id}/messages")
def poll(session_id: str, after_id: int = 0, db: Session = Depends(get_db)):
    """Permite ao widget receber respostas escritas por um colaborador no painel."""
    if not SESSION_RE.match(session_id):
        raise HTTPException(400, "Sessão inválida.")
    conv = get_or_create_conversation(db, "webchat", session_id)
    rows = db.scalars(select(Message).where(
        Message.conversation_id == conv.id, Message.id > after_id, Message.role == "human_agent"
    ).order_by(Message.id)).all()
    db.commit()
    return {"messages": [{"id": m.id, "text": m.content} for m in rows]}
