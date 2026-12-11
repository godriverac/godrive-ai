"""Regras de negócio críticas: preços, confirmação, duplicados, revalidação."""
import json
from datetime import timedelta

from sqlalchemy import func, select

from app.engine.tools import ToolContext, execute_tool
from app.models import Conversation, EventLog, Quote, Reservation, utcnow
from tests.helpers import future

CUSTOMER = {"first_name": "Ana", "last_name": "Silva", "email": "ana@example.com", "phone": "+351 912 345 678"}


def make_ctx(db, turn=1, channel="webchat", ext="sess-0000000000000001"):
    conv = Conversation(channel=channel, external_id=ext)
    db.add(conv)
    db.flush()
    return ToolContext(db=db, conversation=conv, turn=turn)


def search(ctx, **kw):
    args = {"pickup_station": "LIS", "return_station": "LIS", "pickup_datetime": future(10),
            "return_datetime": future(13), **kw}
    res, err = execute_tool(ctx, "search_offers", args)
    assert not err, res
    return res


def first_quote(res, cat="B"):
    return next(o for o in res["offers"] if o["category"] == cat)


def test_search_returns_server_side_quotes(db):
    ctx = make_ctx(db)
    res = search(ctx, extras=["GPS"])
    b = first_quote(res)
    q = db.get(Quote, b["quote_id"])
    assert q.total_price == b["total_price"]
    assert q.extras == ["GPS"]
    assert any("GPS" in line["description"] for line in b["price_lines"])


def test_past_dates_rejected(db):
    ctx = make_ctx(db)
    res, err = execute_tool(ctx, "search_offers", {"pickup_station": "LIS", "return_station": "LIS",
                                                   "pickup_datetime": "2020-01-01T10:00", "return_datetime": "2020-01-03T10:00"})
    assert err and "passou" in res["error"]


def test_confirm_blocked_in_same_turn(db, rentals):
    ctx = make_ctx(db, turn=3)
    q = first_quote(search(ctx))
    prep, err = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    assert not err
    res, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert err and "ainda não confirmou" in res["error"]
    assert db.scalar(select(func.count()).select_from(Reservation)) == 0
    assert rentals._reservations == {}


def test_full_booking_and_no_duplicates(db, rentals):
    ctx = make_ctx(db, turn=1)
    q = first_quote(search(ctx))
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    ctx.turn = 2  # o cliente respondeu "sim"
    res, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert not err, res
    assert res["status"] == "confirmed" and res["reference"].startswith("SIM-")
    assert res["total_price"] == q["total_price"]
    # segunda chamada (ex.: a IA repete) não cria outra reserva
    again, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert not err and again["status"] == "already_confirmed" and again["reference"] == res["reference"]
    assert len(rentals._reservations) == 1
    assert db.scalar(select(func.count()).select_from(Reservation)) == 1
    assert ctx.conversation.outcome == "booked"


def test_rentals_idempotency_key_replay(rentals):
    from app.rentals.base import CustomerData
    from app.engine.tools import _parse_dt
    p, r = _parse_dt(future(5), "x"), _parse_dt(future(7), "x")
    offer = next(o for o in rentals.get_offers("LIS", "LIS", p, r) if o.category.code == "A")
    c = CustomerData("A", "B", "a@b.pt", "+351900000000")
    r1 = rentals.create_reservation("LIS", "LIS", p, r, "A", [], c, offer.total_price, "key-1")
    r2 = rentals.create_reservation("LIS", "LIS", p, r, "A", [], c, offer.total_price, "key-1")
    assert r1.reference == r2.reference and len(rentals._reservations) == 1


def test_duplicate_customer_warning(db):
    ctx = make_ctx(db, turn=1)
    q = first_quote(search(ctx))
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    ctx.turn = 2
    execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    q2 = first_quote(search(ctx), "C")
    prep2, err = execute_tool(ctx, "prepare_reservation", {"quote_id": q2["quote_id"], **CUSTOMER})
    assert not err and prep2["possible_duplicate"]


def test_quote_from_other_conversation_rejected(db):
    ctx1 = make_ctx(db, ext="sess-aaaaaaaaaaaaaaaa")
    q = first_quote(search(ctx1))
    ctx2 = make_ctx(db, ext="sess-bbbbbbbbbbbbbbbb")
    res, err = execute_tool(ctx2, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    assert err and "inexistente" in res["error"]


def test_invented_quote_rejected(db):
    ctx = make_ctx(db)
    res, err = execute_tool(ctx, "prepare_reservation", {"quote_id": "q_inventado", **CUSTOMER})
    assert err


def test_expired_quote_rejected(db):
    ctx = make_ctx(db)
    q = first_quote(search(ctx))
    db.get(Quote, q["quote_id"]).expires_at = utcnow() - timedelta(minutes=1)
    res, err = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    assert err and "expirada" in res["error"]


def test_price_change_detected_before_booking(db, rentals):
    ctx = make_ctx(db, turn=1)
    q = first_quote(search(ctx))
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    rentals.price_drift = 5.0  # o preço no Rentals mudou entretanto
    ctx.turn = 2
    res, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert err and "preço mudou" in res["error"]
    assert rentals._reservations == {}


def test_rentals_failure_is_logged_and_safe(db, rentals):
    ctx = make_ctx(db, turn=1)
    q = first_quote(search(ctx))
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    rentals.fail_next_create = True
    ctx.turn = 2
    res, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert err and "recusou" in res["error"]
    db.flush()
    assert db.scalar(select(func.count()).select_from(EventLog).where(EventLog.kind == "integration_error")) == 1


def test_no_availability(db, rentals):
    ctx = make_ctx(db, turn=1)
    # esgota a categoria M em Faro (frota simulada = 2)
    for i in range(2):
        q = first_quote(search(ctx, pickup_station="FAO", return_station="FAO"), "M")
        prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **{**CUSTOMER, "email": f"c{i}@x.pt"}})
        ctx.turn += 1
        r, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
        assert not err, r
    m = first_quote(search(ctx, pickup_station="FAO", return_station="FAO"), "M")
    assert m["available"] is False and "quote_id" not in m


def test_invalid_email_rejected(db):
    ctx = make_ctx(db)
    q = first_quote(search(ctx))
    res, err = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **{**CUSTOMER, "email": "nao-e-email"}})
    assert err and "Email" in res["error"]


def test_unknown_tool_and_bad_args(db):
    ctx = make_ctx(db)
    assert execute_tool(ctx, "set_price", {"price": 1})[1]
    assert execute_tool(ctx, "search_offers", "texto")[1]
    res, err = execute_tool(ctx, "search_offers", {"pickup_station": "LIS"})
    assert err and "obrigatório" in res["error"]


def test_lookup_requires_matching_identity(db):
    ctx = make_ctx(db, turn=1)
    q = first_quote(search(ctx))
    prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **CUSTOMER})
    ctx.turn = 2
    ref = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})[0]["reference"]
    assert execute_tool(ctx, "lookup_reservation", {"reference": ref, "email_or_last_name": "outro"})[0]["found"] is False
    assert execute_tool(ctx, "lookup_reservation", {"reference": ref, "email_or_last_name": "SILVA"})[0]["found"] is True


def test_change_request_goes_to_human(db):
    ctx = make_ctx(db)
    res, err = execute_tool(ctx, "request_reservation_change", {"reference": "SIM-1", "change": "mais 2 dias"})
    assert not err and res["status"] == "handover_created" and ctx.conversation.status == "human"


def test_one_way_fee_applied(db):
    ctx = make_ctx(db)
    res = search(ctx, return_station="FAO")
    b = first_quote(res)
    assert any("outra estação" in line["description"] for line in b["price_lines"])
    assert json.dumps(res)  # serializável


def test_real_rentals_blocks_bookings_during_test_phase(db, rentals, monkeypatch):
    """Sem ambiente de testes no Way2Rentals: só emails de teste podem gerar reservas reais."""
    from app.engine import tools as t
    from app.config import Settings
    monkeypatch.setattr(rentals, "name", "http")
    monkeypatch.setattr(t, "get_settings", lambda: Settings(rentals_test_customer_emails=("teste@godrive.pt",)))
    ctx = make_ctx(db, turn=1)
    for email, blocked in (("ana@example.com", True), ("teste@godrive.pt", False)):
        q = first_quote(search(ctx))
        prep, _ = execute_tool(ctx, "prepare_reservation", {"quote_id": q["quote_id"], **{**CUSTOMER, "email": email}})
        ctx.turn += 1
        res, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
        assert err == blocked, res
    assert len(rentals._reservations) == 1
