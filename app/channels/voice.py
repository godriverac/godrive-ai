"""Telefone.

A plataforma de voz (recomendada: Vapi) trata do áudio — atender, reconhecer a fala, sintetizar a voz,
interrupções — e chama este servidor como "Custom LLM" num formato compatível com OpenAI
(/chat/completions). Assim o telefone usa exatamente o mesmo cérebro, ferramentas e regras que o
WhatsApp e o chat.

ATENÇÃO: os formatos exatos dos pedidos/eventos da plataforma de voz têm de ser confirmados com a
conta real (ver PROJECT_STATUS.md). O código aceita o formato padrão OpenAI e é tolerante a variações.
"""
from __future__ import annotations

import json
import time
import uuid

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy import select

from app.audit import log_event
from app.config import get_settings
from app.db import SessionLocal
from app.engine.agent import get_or_create_conversation, handle_message
from app.models import Conversation
from app.security import constant_time_equals
from app.settings_store import feature_enabled

router = APIRouter(tags=["voice"])


def _auth(authorization: str | None, x_secret: str | None):
    secret = get_settings().voice_shared_secret
    token = (authorization or "").removeprefix("Bearer ").strip() or (x_secret or "")
    if not constant_time_equals(token, secret):
        raise HTTPException(401, "Não autorizado.")


def _last_user_text(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m.get("role") == "user":
            c = m.get("content")
            if isinstance(c, list):
                return " ".join(p.get("text", "") for p in c if isinstance(p, dict))
            return str(c or "")
    return ""


def _call_id(body: dict, header_call_id: str | None) -> str:
    call = body.get("call") or {}
    return str(call.get("id") or header_call_id or body.get("user") or body.get("metadata", {}).get("call_id")
               or "unknown-" + uuid.uuid4().hex)


@router.post("/voice/v1/chat/completions")
async def chat_completions(request: Request, authorization: str | None = Header(None),
                           x_voice_secret: str | None = Header(None), x_call_id: str | None = Header(None)):
    _auth(authorization, x_voice_secret)
    body = await request.json()
    db = SessionLocal()
    try:
        if not feature_enabled(db, "voice"):
            text = "De momento não consigo atender. Por favor ligue mais tarde."
        else:
            conv = get_or_create_conversation(db, "voice", _call_id(body, x_call_id))
            reply = handle_message(db, conv, _last_user_text(body.get("messages", [])))
            text = reply.text or "Um momento, por favor. Vou passar a chamada a um colega."
            if reply.handed_over:
                log_event(db, "audit", "voice", "transfer_requested", {"conversation": conv.id}, commit=True)
    finally:
        db.close()

    cid, created = "chatcmpl-" + uuid.uuid4().hex, int(time.time())
    model = body.get("model", "godrive-ai")
    if not body.get("stream"):
        return JSONResponse({"id": cid, "object": "chat.completion", "created": created, "model": model,
                             "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                          "finish_reason": "stop"}]})

    def sse():
        def chunk(delta, finish=None):
            return "data: " + json.dumps({"id": cid, "object": "chat.completion.chunk", "created": created,
                                          "model": model, "choices": [{"index": 0, "delta": delta,
                                                                       "finish_reason": finish}]},
                                         ensure_ascii=False) + "\n\n"
        yield chunk({"role": "assistant"})
        # envia por frases para a voz começar a falar mais cedo
        for sentence in text.replace("\n", " ").split(". "):
            if sentence.strip():
                yield chunk({"content": sentence.strip() + (". " if not sentence.endswith((".", "?", "!")) else " ")})
        yield chunk({}, "stop")
        yield "data: [DONE]\n\n"

    return StreamingResponse(sse(), media_type="text/event-stream")


@router.post("/webhooks/voice/events")
async def voice_events(request: Request, authorization: str | None = Header(None),
                       x_voice_secret: str | None = Header(None)):
    """Eventos da plataforma de voz (ex.: fim de chamada com duração e resumo)."""
    _auth(authorization, x_voice_secret)
    body = await request.json()
    msg = body.get("message", body)
    if msg.get("type") not in ("end-of-call-report", "call_ended", "call.ended"):
        return {"ok": True, "ignored": msg.get("type")}
    call = msg.get("call") or {}
    call_id = str(call.get("id") or msg.get("call_id") or "")
    db = SessionLocal()
    try:
        conv = db.scalars(select(Conversation).where(Conversation.channel == "voice",
                                                     Conversation.external_id == call_id)).first()
        if conv is None:  # chamada sem nenhuma fala do cliente (ex.: desligou logo)
            conv = Conversation(channel="voice", external_id=call_id or "unknown", outcome="lost",
                                lost_reason="chamada sem interação")
            db.add(conv)
        duration = msg.get("durationSeconds") or msg.get("duration_seconds")
        if duration is None and msg.get("startedAt") and msg.get("endedAt"):
            from datetime import datetime
            try:
                duration = (datetime.fromisoformat(msg["endedAt"].replace("Z", "+00:00"))
                            - datetime.fromisoformat(msg["startedAt"].replace("Z", "+00:00"))).total_seconds()
            except ValueError:
                duration = None
        if duration is not None:
            conv.duration_seconds = int(float(duration))
        summary = msg.get("summary") or (msg.get("analysis") or {}).get("summary")
        if summary and not conv.summary:
            conv.summary = str(summary)[:2000]
        if conv.outcome is None:
            conv.outcome = "info"
        conv.status = "closed" if conv.status != "human" else conv.status
        db.commit()
        return {"ok": True}
    finally:
        db.close()
