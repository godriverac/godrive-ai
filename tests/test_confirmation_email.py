"""Email de confirmação enviado pelo sistema após a reserva (fase sem pagamento antecipado)."""
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import emailer
from app.engine.tools import ToolContext, execute_tool
from app.main import create_app
from app.models import Conversation, EventLog, Reservation
from app.settings_store import set_setting
from tests.helpers import future
from tests.test_channels_admin import csrf_of, login

CUSTOMER = {"first_name": "Marie", "last_name": "Dubois", "email": "marie@example.com", "phone": "+33612345678"}


def book(db, lang="fr"):
    conv = Conversation(channel="whatsapp", external_id="33612345678", language=lang)
    db.add(conv)
    db.flush()
    ctx = ToolContext(db, conv, 1)
    res, _ = execute_tool(ctx, "search_offers", {"pickup_station": "FAO", "return_station": "FAO",
                                                 "pickup_datetime": future(12), "return_datetime": future(16),
                                                 "extras": ["CHILD_SEAT"]})
    q = next(o for o in res["offers"] if o["category"] == "C")
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    ctx.turn = 2
    done, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert not err, done
    db.commit()
    return done


def test_email_sent_in_customer_language_with_details(db, monkeypatch):
    sent = []
    monkeypatch.setattr(emailer, "_smtp_send", lambda msg: sent.append(msg))
    set_setting(db, "confirmation_email_notes", "Pagamento no levantamento. Caução: 900 €.", "t")
    done = book(db)
    assert done["confirmation_email_sent"] is True and "marie@example.com" in done["next_step"]
    msg = sent[0]
    body = msg.get_body(("plain",)).get_content()
    assert msg["To"] == "marie@example.com" and "Réservation confirmée" in msg["Subject"]
    assert done["reference"] in body and "Faro Aeroporto" in body and "Cadeira de criança" in body
    assert f"{done['total_price']:.2f}" in body and "Caução: 900 €" in body
    assert db.scalars(select(Reservation)).one().email_status == "sent"


def test_email_failure_keeps_booking_and_is_visible(db):
    # SMTP não configurado nos testes → falha controlada
    done = book(db, lang="pt")
    assert done["status"] == "confirmed" and done["confirmation_email_sent"] is False
    assert "equipa" in done["next_step"]
    assert db.scalars(select(Reservation)).one().email_status == "failed"
    assert db.scalar(select(func.count()).select_from(EventLog).where(
        EventLog.action == "confirmation_email_failed")) == 1


def test_resend_from_panel(db, monkeypatch):
    book(db, lang="en")
    sent = []
    monkeypatch.setattr(emailer, "_smtp_send", lambda msg: sent.append(msg))
    rid = db.scalars(select(Reservation)).one().id
    with TestClient(create_app()) as client:
        login(client)
        page = client.get("/admin/reservations")
        assert "Falhou" in page.text
        r = client.post(f"/admin/reservations/{rid}/email", data={"csrf": csrf_of(page.text)})
        assert "Enviado" in r.text
    assert "Booking confirmed" in sent[0]["Subject"]
