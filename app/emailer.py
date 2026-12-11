"""Email de confirmação de reserva, enviado pelo sistema (SMTP da GoDrive).

Fase atual (decisão de 11/12/2026): sem pagamento antecipado — o cliente paga no levantamento.
O texto de condições é editável no painel ("confirmation_email_notes").
"""
from __future__ import annotations

import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import make_msgid

from sqlalchemy.orm import Session

from app.audit import log_event
from app.config import get_settings
from app.models import Conversation, PendingBooking, Quote, Reservation, utcnow
from app.rentals.factory import get_rentals
from app.settings_store import feature_enabled, get_setting

logger = logging.getLogger("godrive.email")

T = {
    "pt": {"subject": "Reserva confirmada {ref} — GoDrive Rent-a-Car", "hello": "Olá {name},",
           "intro": "A sua reserva está confirmada. Seguem os detalhes:", "ref": "Referência",
           "pickup": "Levantamento", "return": "Devolução", "vehicle": "Viatura", "detail": "Detalhe do preço",
           "total": "Total", "notes": "Informações importantes", "bye": "Obrigado por escolher a GoDrive. Até breve!",
           "similar": "ou similar"},
    "en": {"subject": "Booking confirmed {ref} — GoDrive Rent-a-Car", "hello": "Hello {name},",
           "intro": "Your booking is confirmed. Here are the details:", "ref": "Reference",
           "pickup": "Pick-up", "return": "Return", "vehicle": "Vehicle", "detail": "Price breakdown",
           "total": "Total", "notes": "Important information", "bye": "Thank you for choosing GoDrive. See you soon!",
           "similar": "or similar"},
    "es": {"subject": "Reserva confirmada {ref} — GoDrive Rent-a-Car", "hello": "Hola {name}:",
           "intro": "Su reserva está confirmada. Estos son los detalles:", "ref": "Referencia",
           "pickup": "Recogida", "return": "Devolución", "vehicle": "Vehículo", "detail": "Desglose del precio",
           "total": "Total", "notes": "Información importante", "bye": "Gracias por elegir GoDrive. ¡Hasta pronto!",
           "similar": "o similar"},
    "fr": {"subject": "Réservation confirmée {ref} — GoDrive Rent-a-Car", "hello": "Bonjour {name},",
           "intro": "Votre réservation est confirmée. Voici les détails :", "ref": "Référence",
           "pickup": "Prise en charge", "return": "Restitution", "vehicle": "Véhicule", "detail": "Détail du prix",
           "total": "Total", "notes": "Informations importantes", "bye": "Merci d'avoir choisi GoDrive. À bientôt !",
           "similar": "ou similaire"},
    "de": {"subject": "Buchung bestätigt {ref} — GoDrive Rent-a-Car", "hello": "Hallo {name},",
           "intro": "Ihre Buchung ist bestätigt. Hier die Details:", "ref": "Buchungsnummer",
           "pickup": "Abholung", "return": "Rückgabe", "vehicle": "Fahrzeug", "detail": "Preisaufstellung",
           "total": "Gesamt", "notes": "Wichtige Informationen", "bye": "Danke, dass Sie GoDrive gewählt haben!",
           "similar": "oder ähnlich"},
    "it": {"subject": "Prenotazione confermata {ref} — GoDrive Rent-a-Car", "hello": "Gentile {name},",
           "intro": "La sua prenotazione è confermata. Ecco i dettagli:", "ref": "Riferimento",
           "pickup": "Ritiro", "return": "Riconsegna", "vehicle": "Veicolo", "detail": "Dettaglio del prezzo",
           "total": "Totale", "notes": "Informazioni importanti", "bye": "Grazie per aver scelto GoDrive. A presto!",
           "similar": "o simile"},
}


class EmailNotConfigured(Exception):
    pass


def _station_names() -> dict:
    try:
        return {s.code: s.name for s in get_rentals().list_stations()}
    except Exception:  # sem ligação ao Rentals no momento: usa o código
        return {}


def build_confirmation(db: Session, res: Reservation) -> EmailMessage:
    conv = db.get(Conversation, res.conversation_id)
    lang = ((conv.language if conv else None) or "pt")[:2].lower()
    t = T.get(lang, T["en"] if lang != "pt" else T["pt"])
    pb = db.get(PendingBooking, res.pending_booking_id)
    q = db.get(Quote, pb.quote_id) if pb else None
    names = _station_names()
    vehicle = (q.breakdown.get("category_name") if q else None) or res.category_code
    lines = [(line["description"], line["amount"]) for line in (q.breakdown.get("lines", []) if q else [])]
    notes = str(get_setting(db, "confirmation_email_notes") or "").strip()
    st_note = (get_setting(db, "station_notes") or {}).get(res.pickup_station, "")
    first = res.customer_name.split()[0]
    rows = [(t["ref"], res.rentals_reference),
            (t["pickup"], f"{names.get(res.pickup_station, res.pickup_station)} — {res.pickup_at:%d/%m/%Y %H:%M}"),
            (t["return"], f"{names.get(res.return_station, res.return_station)} — {res.return_at:%d/%m/%Y %H:%M}"),
            (t["vehicle"], vehicle if any(w in vehicle.lower() for w in ("similar", "simil", "ähnlich"))
             else f"{vehicle} ({t['similar']})")]

    text = [t["hello"].format(name=first), "", t["intro"], ""]
    text += [f"{k}: {v}" for k, v in rows]
    if lines:
        text += ["", t["detail"] + ":"] + [f"  - {d}: {a:.2f} {res.currency}" for d, a in lines]
    text += ["", f"{t['total']}: {res.total_price:.2f} {res.currency}"]
    if notes or st_note:
        text += ["", t["notes"] + ":", notes] + ([st_note] if st_note else [])
    text += ["", t["bye"], "GoDrive Rent-a-Car"]

    e = html.escape
    body = "".join(f"<tr><td style='padding:6px 12px;color:#6b7385'>{e(k)}</td><td style='padding:6px 12px'><b>{e(str(v))}</b></td></tr>" for k, v in rows)
    detail = "".join(f"<tr><td style='padding:3px 12px'>{e(d)}</td><td style='padding:3px 12px;text-align:right'>{a:.2f} {e(res.currency)}</td></tr>" for d, a in lines)
    notes_html = "<br>".join(e(x) for x in (notes + ("\n" + st_note if st_note else "")).splitlines())
    html_body = f"""<div style="font-family:Arial,sans-serif;max-width:600px;color:#18202f">
<h2 style="color:#0b5fff">GoDrive Rent-a-Car</h2><p>{e(t['hello'].format(name=first))}</p><p>{e(t['intro'])}</p>
<table style="border-collapse:collapse;background:#f5f7fb;width:100%">{body}</table>
{f"<h3>{e(t['detail'])}</h3><table style='width:100%'>{detail}</table>" if detail else ""}
<p style="font-size:18px">{e(t['total'])}: <b>{res.total_price:.2f} {e(res.currency)}</b></p>
{f"<h3>{e(t['notes'])}</h3><p>{notes_html}</p>" if notes_html else ""}
<p>{e(t['bye'])}</p></div>"""

    s = get_settings()
    msg = EmailMessage()
    msg["Subject"] = t["subject"].format(ref=res.rentals_reference)
    msg["From"] = s.email_from or "GoDrive Rent-a-Car <reservas@godrive.pt>"
    msg["To"] = res.customer_email
    if s.email_bcc:
        msg["Bcc"] = s.email_bcc
    msg["Message-ID"] = make_msgid(domain="godrive.pt")
    msg.set_content("\n".join(text))
    msg.add_alternative(html_body, subtype="html")
    return msg


def _smtp_send(msg: EmailMessage) -> None:
    s = get_settings()
    if not (s.smtp_host and s.email_from):
        raise EmailNotConfigured("SMTP_HOST / EMAIL_FROM em falta.")
    ctx = ssl.create_default_context()
    if s.smtp_port == 465:
        with smtplib.SMTP_SSL(s.smtp_host, s.smtp_port, timeout=20, context=ctx) as smtp:
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password or "")
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls(context=ctx)
            if s.smtp_username:
                smtp.login(s.smtp_username, s.smtp_password or "")
            smtp.send_message(msg)


def send_confirmation(db: Session, res: Reservation, actor: str = "system") -> bool:
    """Envia o email. Nunca lança exceção: a reserva já existe; uma falha fica visível no painel."""
    if not feature_enabled(db, "confirmation_email"):
        res.email_status = "disabled"
        return False
    try:
        _smtp_send(build_confirmation(db, res))
        res.email_status, res.email_sent_at = "sent", utcnow()
        log_event(db, "audit", actor, "confirmation_email_sent", {"reservation": res.rentals_reference})
        return True
    except Exception as exc:  # inclui EmailNotConfigured e erros SMTP
        res.email_status = "failed"
        logger.warning("Falha no email de confirmação %s: %s", res.rentals_reference, exc)
        log_event(db, "integration_error", "email", "confirmation_email_failed",
                  {"reservation": res.rentals_reference, "error": str(exc)[:300]})
        return False
