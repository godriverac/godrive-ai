"""Indicadores do painel de gestão."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.engine.llm import get_llm, LLMNotConfigured
from app.models import Conversation, EventLog, Handover, Payment, Quote, QuoteRequest, Reservation, utcnow
from app.rentals.factory import get_rentals


def dashboard(db: Session, days: int = 30) -> dict:
    since = utcnow() - timedelta(days=days)
    convs = db.scalars(select(Conversation).where(Conversation.created_at >= since)).all()
    res = db.scalars(select(Reservation).where(Reservation.created_at >= since)).all()

    by_channel = Counter(c.channel for c in convs)
    voice = [c for c in convs if c.channel == "voice"]
    answered = [c for c in voice if c.turn_count > 0]
    quoted = set(db.scalars(select(Quote.conversation_id).where(Quote.created_at >= since)).all())
    quoted |= set(db.scalars(select(QuoteRequest.conversation_id).where(QuoteRequest.created_at >= since)).all())
    booked_convs = {r.conversation_id for r in res}
    # modo pedidos de orçamento: o colaborador marca o pedido como "Reservou"
    booked_convs |= set(db.scalars(select(QuoteRequest.conversation_id).where(
        QuoteRequest.created_at >= since, QuoteRequest.status == "booked")).all())
    conversion = (len(booked_convs & quoted) / len(quoted) * 100) if quoted else 0.0
    rev_channel: dict[str, float] = defaultdict(float)
    rev_station: dict[str, float] = defaultdict(float)
    for r in res:
        rev_channel[r.channel] += r.total_price
        rev_station[r.pickup_station] += r.total_price
    durations = [c.duration_seconds for c in voice if c.duration_seconds]
    return {
        "days": days,
        "calls_received": len(voice),
        "calls_answered": len(answered),
        "whatsapp_conversations": by_channel.get("whatsapp", 0),
        "webchat_conversations": by_channel.get("webchat", 0),
        "quote_requests": len(quoted),
        "reservations": len(res) + db.scalar(select(func.count()).select_from(QuoteRequest).where(
            QuoteRequest.created_at >= since, QuoteRequest.status == "booked")),
        "conversion_rate": round(conversion, 1),
        "reservations_value": round(sum(r.total_price for r in res), 2),
        "revenue_by_channel": {k: round(v, 2) for k, v in sorted(rev_channel.items())},
        "revenue_by_station": {k: round(v, 2) for k, v in sorted(rev_station.items())},
        "sources": dict(Counter(("Anúncio" if (c.source or "").startswith("anúncio") else "Direto")
                                for c in convs if c.channel == "whatsapp").most_common()),
        "languages": dict(Counter((c.language or "?") for c in convs).most_common()),
        "avg_call_seconds": round(sum(durations) / len(durations)) if durations else None,
        "ai_cost_usd": round(sum(c.ai_cost_usd for c in convs), 2),
        "lost_reasons": dict(Counter(c.lost_reason for c in convs if c.lost_reason).most_common(10)),
        "open_quote_requests": db.scalar(select(func.count()).select_from(QuoteRequest).where(QuoteRequest.status == "open")),
        "payments_pending": db.scalar(select(func.count()).select_from(Payment).where(
            Payment.status.in_(("awaiting_link", "link_sent", "overdue")))),
        "payments_overdue": db.scalar(select(func.count()).select_from(Payment).where(Payment.status == "overdue")),
        "open_handovers": db.scalar(select(func.count()).select_from(Handover).where(Handover.status == "open")),
        "integration_errors": db.scalar(select(func.count()).select_from(EventLog).where(
            EventLog.kind == "integration_error", EventLog.created_at >= since)),
    }


def service_status(db: Session) -> list[dict]:
    s = get_settings()
    out = []
    try:
        r = get_rentals()
        ok = r.health()
        out.append({"service": "Rentals", "ok": ok,
                    "detail": {"mock": "SIMULAÇÃO (dados fictícios)",
                               "off": "sem ligação — modo pedidos de orçamento (o assistente não dá preços)"}.get(
                        r.name, "ligado" if ok else "sem resposta / por configurar")})
    except Exception as exc:  # pragma: no cover
        out.append({"service": "Rentals", "ok": False, "detail": str(exc)[:200]})
    try:
        get_llm()
        out.append({"service": "Inteligência artificial", "ok": True, "detail": f"{s.llm_provider} · {s.llm_model}"})
    except LLMNotConfigured:
        out.append({"service": "Inteligência artificial", "ok": False, "detail": "chave da API em falta"})
    out.append({"service": "WhatsApp", "ok": bool(s.whatsapp_access_token and s.whatsapp_app_secret),
                "detail": "configurado" if s.whatsapp_access_token else "por configurar"})
    out.append({"service": "Telefone", "ok": bool(s.voice_shared_secret),
                "detail": "configurado" if s.voice_shared_secret else "por configurar"})
    try:
        db.execute(select(1))
        out.append({"service": "Base de dados", "ok": True, "detail": s.database_url.split("://")[0]})
    except Exception as exc:  # pragma: no cover
        out.append({"service": "Base de dados", "ok": False, "detail": str(exc)[:200]})
    return out
