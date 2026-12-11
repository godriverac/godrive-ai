"""Modelo de dados do GoDrive AI."""
from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_urlsafe(12)}"


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("conv"))
    channel: Mapped[str] = mapped_column(String(20), index=True)  # whatsapp | voice | webchat
    external_id: Mapped[str] = mapped_column(String(200), index=True)  # nº WhatsApp, id da chamada, sessão web
    language: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="ai")  # ai | human | closed
    outcome: Mapped[str | None] = mapped_column(String(40))  # booked | quote_only | info | lost | handover
    lost_reason: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    customer_name: Mapped[str | None] = mapped_column(String(200))
    marketing_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str | None] = mapped_column(String(300))  # origem: anúncio (Click-to-WhatsApp), site, etc.
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    turn_count: Mapped[int] = mapped_column(Integer, default=0)
    ai_input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ai_output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    ai_cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    messages: Mapped[list[Message]] = relationship(back_populates="conversation", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # user | assistant | tool | system_note
    content: Mapped[str] = mapped_column(Text)
    data: Mapped[dict | None] = mapped_column(JSON)  # blocos de ferramentas (formato do LLM)
    turn: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class Quote(Base):
    """Cotação guardada no servidor. A IA só refere o ID — nunca define o preço."""
    __tablename__ = "quotes"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("q"))
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    pickup_station: Mapped[str] = mapped_column(String(20))
    return_station: Mapped[str] = mapped_column(String(20))
    pickup_at: Mapped[datetime] = mapped_column(DateTime)
    return_at: Mapped[datetime] = mapped_column(DateTime)
    category_code: Mapped[str] = mapped_column(String(20))
    extras: Mapped[list] = mapped_column(JSON, default=list)
    total_price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    breakdown: Mapped[dict] = mapped_column(JSON)
    rentals_quote_ref: Mapped[str | None] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PendingBooking(Base):
    """Reserva preparada, à espera de confirmação expressa do cliente num turno posterior."""
    __tablename__ = "pending_bookings"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pb"))
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    quote_id: Mapped[str] = mapped_column(ForeignKey("quotes.id"))
    customer: Mapped[dict] = mapped_column(JSON)
    prepared_turn: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="awaiting_confirmation")  # ... | confirmed | cancelled | failed
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True, default=lambda: secrets.token_hex(16))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (UniqueConstraint("pending_booking_id", name="uq_reservation_pending"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    pending_booking_id: Mapped[str] = mapped_column(ForeignKey("pending_bookings.id"))
    rentals_reference: Mapped[str] = mapped_column(String(100), unique=True)
    channel: Mapped[str] = mapped_column(String(20))
    pickup_station: Mapped[str] = mapped_column(String(20), index=True)
    return_station: Mapped[str] = mapped_column(String(20))
    pickup_at: Mapped[datetime] = mapped_column(DateTime)
    return_at: Mapped[datetime] = mapped_column(DateTime)
    category_code: Mapped[str] = mapped_column(String(20))
    total_price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    customer_email: Mapped[str] = mapped_column(String(200), index=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    email_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | sent | failed | disabled
    email_sent_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Handover(Base):
    __tablename__ = "handovers"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    reason: Mapped[str] = mapped_column(String(500))
    urgency: Mapped[str] = mapped_column(String(10), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | resolved
    resolved_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class EventLog(Base):
    """Registo de auditoria e de erros de integração."""
    __tablename__ = "event_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)  # audit | integration_error | booking | security
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(200))
    details: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ProcessedInbound(Base):
    """Evita processar duas vezes a mesma mensagem (o WhatsApp reenvia webhooks)."""
    __tablename__ = "processed_inbound"
    external_message_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Setting(Base):
    """Configurações editáveis no painel (instruções, FAQ, horários, funcionalidades...)."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | str | bool | None] = mapped_column(JSON)
    updated_by: Mapped[str | None] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="agent")  # admin | manager | agent
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class QuoteRequest(Base):
    """Pedido de orçamento recolhido pelo assistente quando não há ligação ao Rentals."""
    __tablename__ = "quote_requests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    channel: Mapped[str] = mapped_column(String(20))
    contact: Mapped[str] = mapped_column(String(200))
    customer_name: Mapped[str | None] = mapped_column(String(200))
    pickup_location: Mapped[str] = mapped_column(String(200))
    return_location: Mapped[str] = mapped_column(String(200))
    pickup_at: Mapped[datetime] = mapped_column(DateTime)
    return_at: Mapped[datetime] = mapped_column(DateTime)
    passengers: Mapped[int | None] = mapped_column(Integer)
    needs: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | answered | booked | lost
    handled_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime)


class Payment(Base):
    """Pagamento total de uma reserva por link (Reduniq). O assistente nunca vê dados de cartão."""
    __tablename__ = "payments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.id"), unique=True, index=True)
    amount: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    status: Mapped[str] = mapped_column(String(20), default="awaiting_link")
    # awaiting_link -> link_sent -> paid | overdue -> cancelled
    link_url: Mapped[str | None] = mapped_column(String(1000))
    provider_ref: Mapped[str | None] = mapped_column(String(255))
    deadline: Mapped[datetime] = mapped_column(DateTime, index=True)
    updated_by: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
