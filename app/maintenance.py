"""Tarefas de manutenção. Uso: python -m app.maintenance purge

`purge` aplica a política de retenção (RGPD): apaga conversas e mensagens com mais de
RETENTION_DAYS dias, exceto as que deram origem a reservas (estas ficam anonimizadas no texto).
Agendar diariamente no servidor de alojamento.
"""
from __future__ import annotations

import sys
from datetime import timedelta

from sqlalchemy import delete, select

from app.audit import log_event
from app.config import get_settings
from app.db import SessionLocal, init_engine
from app.models import Conversation, Handover, Message, PendingBooking, ProcessedInbound, Quote, Reservation, utcnow


def purge(days: int | None = None) -> dict:
    days = days or get_settings().retention_days
    cutoff = utcnow() - timedelta(days=days)
    db = SessionLocal()
    try:
        old = db.scalars(select(Conversation.id).where(Conversation.updated_at < cutoff)).all()
        booked = set(db.scalars(select(Reservation.conversation_id).where(Reservation.conversation_id.in_(old))).all())
        n_msgs = db.execute(delete(Message).where(Message.conversation_id.in_(old))).rowcount
        to_delete = [c for c in old if c not in booked]
        db.execute(delete(Handover).where(Handover.conversation_id.in_(to_delete)))
        db.execute(delete(PendingBooking).where(PendingBooking.conversation_id.in_(to_delete)))
        db.execute(delete(Quote).where(Quote.conversation_id.in_(to_delete)))
        db.execute(delete(Conversation).where(Conversation.id.in_(to_delete)))
        for cid in booked:  # mantém o registo comercial, sem conteúdo pessoal das mensagens
            c = db.get(Conversation, cid)
            c.summary, c.external_id = None, "anonimizado"
        db.execute(delete(ProcessedInbound).where(ProcessedInbound.created_at < utcnow() - timedelta(days=7)))
        result = {"messages_deleted": n_msgs, "conversations_deleted": len(to_delete), "anonymised": len(booked)}
        log_event(db, "audit", "system", "retention_purge", result)
        db.commit()
        return result
    finally:
        db.close()


if __name__ == "__main__":
    init_engine()
    if len(sys.argv) > 1 and sys.argv[1] == "purge":
        print(purge())
    elif len(sys.argv) > 1 and sys.argv[1] == "payments":
        from app.payments import flag_overdue
        db = SessionLocal()
        print({"overdue": flag_overdue(db)})
        db.close()
    else:
        print(__doc__)
