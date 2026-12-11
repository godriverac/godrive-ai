"""Pagamento total por link (Reduniq).

Fase atual: o link é criado por um colaborador na plataforma Reduniq e colado no painel; o
sistema envia-o ao cliente, regista o pagamento no Way2Rentals e controla o prazo.
Quando a Reduniq der acesso à API, `create_link()` passa a ser automático — o resto não muda.

Horas: tudo em hora de Lisboa (como as datas das reservas).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import log_event
from app.engine.tools import now_lisbon
from app.models import Conversation, Message, Payment, Reservation
from app.rentals.base import RentalsError
from app.rentals.factory import get_rentals
from app.settings_store import get_setting

URL_RE = re.compile(r"^https://[^\s]+$")
MIN_HOURS_BEFORE_PICKUP = 3

LINK_MESSAGE = {
    "pt": ("Olá {name}! Para garantir a sua reserva {ref} ({amount:.2f} €), efetue o pagamento neste link seguro "
           "até {deadline}: {url}\nSe o pagamento não for feito até essa hora, a reserva poderá ser anulada."),
    "en": ("Hello {name}! To secure your booking {ref} (€{amount:.2f}), please pay using this secure link "
           "by {deadline}: {url}\nIf payment is not received by then, the booking may be cancelled."),
}
PAID_MESSAGE = {
    "pt": "Pagamento recebido — obrigado! A sua reserva {ref} está garantida.",
    "en": "Payment received — thank you! Your booking {ref} is secured.",
}


class PaymentError(Exception):
    pass


def payment_deadline(db: Session, pickup_at: datetime, now: datetime | None = None) -> datetime:
    """48 h (configurável) para pagar; se o levantamento for antes disso, até 3 h antes do levantamento."""
    now = now or now_lisbon()
    hours = int(get_setting(db, "payment_deadline_hours") or 48)
    deadline = min(now + timedelta(hours=hours), pickup_at - timedelta(hours=MIN_HOURS_BEFORE_PICKUP))
    return max(deadline, now + timedelta(hours=1))


def create_for_reservation(db: Session, reservation: Reservation) -> Payment:
    p = Payment(reservation_id=reservation.id, amount=reservation.total_price, currency=reservation.currency,
                deadline=payment_deadline(db, reservation.pickup_at))
    db.add(p)
    log_event(db, "audit", "system", "payment_created",
              {"reservation": reservation.rentals_reference, "amount": reservation.total_price})
    return p


def _lang(conv: Conversation | None) -> str:
    return "pt" if not conv or (conv.language or "pt").startswith("pt") else "en"


def _deliver(db: Session, conv: Conversation | None, text: str) -> bool:
    """Envia pelo canal da conversa. Devolve False se o canal não permitir (ex.: telefone)."""
    if conv is None or conv.channel == "voice":
        return False
    if conv.channel == "whatsapp":
        from app.channels.whatsapp import sender
        sender.send_text(conv.external_id, text)
    db.add(Message(conversation_id=conv.id, role="human_agent", content=text, turn=conv.turn_count))
    return True


def send_link(db: Session, payment: Payment, url: str, actor: str) -> bool:
    url = (url or "").strip()
    if not URL_RE.match(url) or len(url) > 1000:
        raise PaymentError("O link tem de começar por https://")
    if payment.status not in ("awaiting_link", "link_sent", "overdue"):
        raise PaymentError(f"Pagamento no estado '{payment.status}'.")
    res = db.get(Reservation, payment.reservation_id)
    conv = db.get(Conversation, res.conversation_id)
    lang = _lang(conv)
    text = LINK_MESSAGE[lang].format(name=res.customer_name.split()[0], ref=res.rentals_reference,
                                     amount=payment.amount, deadline=payment.deadline.strftime("%d/%m %H:%M"),
                                     url=url)
    delivered = _deliver(db, conv, text)
    payment.link_url, payment.status, payment.updated_by = url, "link_sent", actor
    log_event(db, "audit", actor, "payment_link_sent", {"reservation": res.rentals_reference, "delivered": delivered})
    db.commit()
    return delivered


def mark_paid(db: Session, payment: Payment, provider_ref: str, actor: str) -> None:
    if payment.status == "paid":
        return
    if payment.status == "cancelled":
        raise PaymentError("A reserva já foi anulada.")
    provider_ref = (provider_ref or "").strip()[:255]
    if not provider_ref:
        raise PaymentError("Indique a referência da transação Reduniq.")
    res = db.get(Reservation, payment.reservation_id)
    try:
        get_rentals().register_payment(res.rentals_reference, payment.amount, f"REDUNIQ {provider_ref}")
        synced = True
    except RentalsError as exc:
        synced = False
        log_event(db, "integration_error", "rentals", "register_payment", {"error": str(exc)[:300],
                                                                           "reservation": res.rentals_reference})
    payment.status, payment.provider_ref, payment.paid_at, payment.updated_by = "paid", provider_ref, now_lisbon(), actor
    conv = db.get(Conversation, res.conversation_id)
    _deliver(db, conv, PAID_MESSAGE[_lang(conv)].format(ref=res.rentals_reference))
    log_event(db, "audit", actor, "payment_paid", {"reservation": res.rentals_reference, "synced_rentals": synced})
    db.commit()
    if not synced:
        raise PaymentError("Pagamento registado aqui, mas NÃO no Way2Rentals — registe-o lá manualmente.")


def cancel_unpaid(db: Session, payment: Payment, actor: str) -> None:
    if payment.status == "paid":
        raise PaymentError("Esta reserva já está paga — anular exige reembolso, tratar fora do sistema.")
    res = db.get(Reservation, payment.reservation_id)
    get_rentals().cancel_reservation(res.rentals_reference)
    payment.status, payment.updated_by = "cancelled", actor
    log_event(db, "audit", actor, "reservation_cancelled_unpaid", {"reservation": res.rentals_reference})
    db.commit()


def flag_overdue(db: Session) -> int:
    """Marca como 'prazo expirado' (não anula sozinho: a anulação é feita no painel com um clique)."""
    now = now_lisbon()
    rows = db.scalars(select(Payment).where(Payment.status.in_(("awaiting_link", "link_sent")),
                                            Payment.deadline < now)).all()
    for p in rows:
        p.status = "overdue"
        log_event(db, "audit", "system", "payment_overdue", {"payment": p.id})
    db.commit()
    return len(rows)
