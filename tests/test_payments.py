"""Pagamento total por link (Reduniq, fase manual)."""
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.channels import whatsapp as wa
from app.db import SessionLocal
from app.engine.tools import ToolContext, execute_tool, now_lisbon
from app.main import create_app
from app.models import Conversation, Payment
from app.payments import PaymentError, flag_overdue, mark_paid, payment_deadline, send_link
from app.settings_store import set_setting
from tests.helpers import future
from tests.test_channels_admin import csrf_of, login

CUSTOMER = {"first_name": "Ana", "last_name": "Silva", "email": "ana@example.com", "phone": "+351912345678"}


def book(db, days=10, ext="351911000001"):
    set_setting(db, "features", {"payment_links": True, "webchat": True, "whatsapp": True, "voice": True}, "t")
    conv = Conversation(channel="whatsapp", external_id=ext)
    db.add(conv)
    db.flush()
    ctx = ToolContext(db, conv, 1)
    res, _ = execute_tool(ctx, "search_offers", {"pickup_station": "LIS", "return_station": "LIS",
                                                 "pickup_datetime": future(days), "return_datetime": future(days + 3)})
    q = next(o for o in res["offers"] if o["category"] == "B")
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    ctx.turn = 2
    done, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert not err, done
    db.commit()
    return done, db.scalars(select(Payment)).one()


def test_deadline_rules(db):
    now = now_lisbon().replace(microsecond=0)
    assert payment_deadline(db, now + timedelta(days=10), now) == now + timedelta(hours=48)
    assert payment_deadline(db, now + timedelta(hours=20), now) == now + timedelta(hours=17)  # 3 h antes
    assert payment_deadline(db, now + timedelta(hours=2), now) == now + timedelta(hours=1)    # mínimo 1 h


def test_booking_creates_full_payment_and_ai_is_told(db, rentals):
    done, pay = book(db)
    assert pay.amount == done["total_price"] and pay.status == "awaiting_link"
    assert "link de pagamento" in done["next_step"] and "Nunca peças dados de cartão" in done["next_step"]


def test_link_paid_flow_syncs_rentals_and_notifies(db, rentals):
    wa.sender.sent.clear()
    done, pay = book(db)
    try:
        send_link(db, pay, "http://inseguro", "colega")
        raise AssertionError("devia recusar http")
    except PaymentError:
        pass
    assert send_link(db, pay, "https://pay.reduniq.pt/abc", "colega") is True
    assert "https://pay.reduniq.pt/abc" in wa.sender.sent[-1]["text"]["body"]
    mark_paid(db, pay, "TX123", "colega")
    assert pay.status == "paid" and rentals._reservations[done["reference"]]["paid"]["amount"] == pay.amount
    assert "Pagamento recebido" in wa.sender.sent[-1]["text"]["body"]


def test_overdue_and_cancel_from_panel(db, rentals):
    done, pay = book(db)
    pay.deadline = now_lisbon() - timedelta(minutes=1)
    db.commit()
    assert flag_overdue(db) == 1
    with TestClient(create_app()) as client:
        login(client)
        page = client.get("/admin/payments")
        assert page.status_code == 200 and "Prazo expirado" in page.text
        r = client.post(f"/admin/payments/{pay.id}/cancel", data={"csrf": csrf_of(page.text)})
        assert r.status_code == 200 and "Reserva anulada no Way2Rentals" in r.text
    assert rentals._reservations[done["reference"]]["status"] == "cancelled"
    s = SessionLocal()
    assert s.get(Payment, pay.id).status == "cancelled"
    s.close()
