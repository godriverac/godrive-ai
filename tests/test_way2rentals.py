"""Adaptador Way2Rentals contra um servidor de imitação construído a partir dos exemplos da documentação v2.0.

Não substitui o teste real (que exige o IP na lista branca do Way2Rentals), mas garante que o
cálculo do token, os formatos dos pedidos e as regras de segurança estão corretos.
"""
import json
from datetime import timedelta
from urllib.parse import parse_qs

import httpx
import pytest

from app.engine.tools import ToolContext, execute_tool, now_lisbon
from app.models import Conversation
from app.rentals.base import CustomerData, RentalsConflict
from app.rentals.factory import set_rentals
from app.rentals.way2rentals import Way2RentalsClient, _charge, make_auth_token

USER, PW, SECRET, RENT = "teste.user", "pw-de-teste", "segredo-de-teste", 999
CHALLENGE = "e71345514eed897e28513432b74b4fbbae4a01564b91d75323e3efd262f454c4"


def ok(data):
    return httpx.Response(200, json={"status": 200, "info": "OK", "data": data, "uidx": "x1"})


class FakeW2R:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.bookings: dict[str, dict] = {}
        self.next_id = 500
        self.extra_on_create = 0.0  # simula o Way2Rentals a calcular mais do que o previsto
        self.expire_token_once = False
        self.logins = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        ep = request.url.path.split("/v2.0/")[-1]
        if ep == "auth/login":
            assert request.headers.get("username") == USER
            self.logins += 1
            return ok(CHALLENGE)
        if request.headers.get("auth-token") != make_auth_token(CHALLENGE, PW, SECRET):
            return httpx.Response(403, json={"status": 403, "info": "Forbidden", "data": None, "uidx": "x"})
        if self.expire_token_once:
            self.expire_token_once = False
            return httpx.Response(403, json={"status": 403, "info": "Forbidden", "data": None, "uidx": "x"})
        # O Way2Rentals só aceita formulário (confirmado a 11/12/2026): rejeitar JSON como o servidor real.
        assert request.headers.get("content-type", "").startswith("application/x-www-form-urlencoded"), \
            "o corpo tem de ser formulário"
        body = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        assert body.get("rentid") == str(RENT)
        self.calls.append((ep, body))
        return getattr(self, ep.replace("/", "_"))(body)

    def rents_getLocals(self, b):
        hours = {d: [{"begin": "08:00", "end": "22:00"}] for d in ("seg", "ter", "qua", "qui", "sex", "sab", "dom")}
        return ok([{"id_local": "1", "designation": "Porto Aeroporto", "is_available": "1", "id_estacao": "1",
                    "working_hours": hours},
                   {"id_local": "2", "designation": "Lisboa", "is_available": "1", "id_estacao": "2",
                    "working_hours": hours}])

    def vehicles_getGroups(self, b):
        return ok([{"id": "1", "code": "ECONOMY DIESEL 2", "description": "Económico Diesel", "file": None},
                   {"id": "2", "code": "ECONOMY MINI", "description": "Mini", "file": None}])

    def availability_getAvailabilityByGroup(self, b):
        assert {"dateStart", "timeStart", "dateEnd", "timeEnd", "localid", "localid_in"} <= set(b)
        fees = [{"item_type": "Fee", "item_id": "1", "item_name": "Aeroporto - Entrega", "currency": "EUR",
                 "price_with_vat": "20.00"}]
        rows = [
            {"vehicle_group": "RENAULT CLIO DCI OR SIMILAR", "vehicle_group_id": "1", "vehicle_group_cod": "ECONOMY DIESEL 2",
             "price_id": 0, "price_description": "Default", "qty_vehicles_availabe": 18,
             "model_features": {"capacity": "5", "transmission": "Manual", "excess": 800},
             "booking": {"num_days": 4, "price": 100, "price_poa": 110},
             "booking_value": {"price_with_vat": 100, "price_with_vat_poa": 110, "currency": "EUR"},
             "additional_booking_values": fees},
            {"vehicle_group": "RENAULT CLIO DCI OR SIMILAR", "vehicle_group_id": "1", "vehicle_group_cod": "ECONOMY DIESEL 2",
             "price_id": 1, "price_description": "Zero Excess", "qty_vehicles_availabe": 18,
             "model_features": {"capacity": "5", "transmission": "Manual", "excess": 0},
             "booking": {"num_days": 4, "price": 160, "price_poa": 170},
             "booking_value": {"price_with_vat": 160, "price_with_vat_poa": 170, "currency": "EUR"},
             "additional_booking_values": fees},
            {"vehicle_group": "FIAT PANDA OR SIMILAR", "vehicle_group_id": "2", "vehicle_group_cod": "ECONOMY MINI",
             "price_id": 0, "price_description": "Default", "qty_vehicles_availabe": 0,
             "model_features": {"capacity": "5", "transmission": "Manual", "excess": 1200},
             "booking": {"num_days": 4, "price": 80}, "booking_value": {"price_with_vat": 80, "currency": "EUR"},
             "additional_booking_values": []},
        ]
        if b.get("vehicleGroup"):
            rows = [r for r in rows if r["vehicle_group_id"] == str(b["vehicleGroup"])]
        return ok(rows)

    def vehicles_getExtras(self, b):
        assert "stationId" in b
        return ok([{"id": "1", "name": "GPS", "cost_type": "1", "cost": "5.00", "cost_max": "15.00", "cost_min": "0"},
                   {"id": "3", "name": "Cadeira de criança", "cost_type": "2", "cost": "25.00", "cost_max": "0"}])

    def vehicles_getInsurances(self, b):
        return ok([{"id": "7", "name": "Premium", "cost_type": "1", "cost": "12", "cost_max": 0}])

    def booking_createBookingMinified(self, b):
        for k in ("date_start", "time_start", "date_end", "time_end", "vehicle_group", "driver_name",
                  "id_local_in", "id_local_out"):
            assert k in b, k
        extras = json.loads(b.get("vehicle_extras") or "[]")
        assert isinstance(extras, list), "extras têm de ser lista JSON de ids"
        price = 170 if b.get("price_id") == "1" else 110  # poa
        total = price + 20 + (15 if 1 in extras else 0) + self.extra_on_create
        bid = str(self.next_id)
        self.next_id += 1
        self.bookings[bid] = {"id": bid, "status": "Please check", "valueTotal": f"{total:.2f}",
                              "startDate": f"{b['date_start']} {b['time_start']}:00",
                              "endDate": f"{b['date_end']} {b['time_end']}:00", "carGroupId": str(b["vehicle_group"]),
                              "stationOut": {"name": "Porto Aeroporto"}, "stationIn": {"name": "Porto Aeroporto"},
                              "drivers": [{"email": b.get("driver_email"), "primary_driver": 1}]}
        return ok(self.bookings[bid])

    def booking_confirmBooking(self, b):
        bk = self.bookings[str(b["bookingid"])]
        bk["status"] = "Confirmed"
        return ok(bk)

    def booking_cancelBooking(self, b):
        bk = self.bookings[str(b["bookingid"])]
        bk["status"] = "Abrogated"
        return ok(bk)

    def booking_addPayment(self, b):
        for k in ("documentId", "paymentType", "paymentMode", "value", "reference"):
            assert k in b, k
        self.bookings[str(b["documentId"])]["paid"] = b
        return ok({"id": b["documentId"]})

    def booking_getBooking(self, b):
        return ok(self.bookings.get(str(b["bookingid"])))


@pytest.fixture
def w2r():
    fake = FakeW2R()
    client = Way2RentalsClient("https://api.test/v2.0", USER, PW, SECRET, RENT,
                               http=httpx.Client(transport=httpx.MockTransport(fake)))
    set_rentals(client)
    return client, fake


def dates(days=10, length=4):
    p = (now_lisbon() + timedelta(days=days)).replace(hour=10, minute=0, second=0, microsecond=0)
    return p, p + timedelta(days=length)


def test_token_matches_documentation_example():
    # Exemplo da página 4 da documentação: password "MyPassword", secret "MySecret".
    assert make_auth_token(CHALLENGE, "MyPassword", "MySecret") == \
        "6bb522bb259424e9013a41c3adb6b7590065365c6aa0bbe4132580643af3c492"


def test_charge_rules():
    assert _charge("1", "5.00", "0", "15.00", 4) == 15.0  # por dia, limitado ao máximo
    assert _charge("1", "5.00", "30", "0", 4) == 30.0     # mínimo
    assert _charge("2", "25.00", "0", "0", 4) == 25.0     # por contrato


def test_stations_and_offers(w2r):
    client, fake = w2r
    st = client.list_stations()
    assert [s.code for s in st] == ["1", "2"] and "seg 08:00-22:00" in st[0].opening_hours
    p, r = dates()
    offers = client.get_offers("1", "1", p, r, ["E1"])
    by = {o.category.code: o for o in offers}
    assert set(by) == {"1", "1-1", "2"}
    assert by["1"].total_price == 110 + 20 + 15  # preço PoA + taxa automática + GPS (máx. 15)
    assert by["1-1"].excess == 0 and "Zero Excess" in by["1-1"].lines[0].description
    assert by["2"].available is False
    assert fake.logins == 1  # token reutilizado entre pedidos


def test_relogin_once_when_token_rejected(w2r):
    client, fake = w2r
    client.list_stations()
    fake.expire_token_once = True
    client._cache.clear()
    assert client.list_stations()
    assert fake.logins == 2


def test_booking_two_steps_and_payload(w2r):
    client, fake = w2r
    p, r = dates()
    c = CustomerData("Ana", "Silva", "ana@example.com", "+351912345678", flight_number="TP1234")
    res = client.create_reservation("1", "1", p, r, "1-1", ["E1", "S7"], c, 205.0, "idem-123", channel="whatsapp")
    assert res.status == "confirmed" and res.reference == "500" and res.total_price == 205.0
    eps = [e for e, _ in fake.calls]
    assert eps[-2:] == ["booking/createBookingMinified", "booking/confirmBooking"]
    payload = dict(fake.calls)["booking/createBookingMinified"]
    assert payload["price_id"] == "1" and payload["poa"] == "1" and payload["voucher"].startswith("GDAI-")
    assert payload["vehicle_extras"] == "[1]" and payload["vehicle_insurances"] == "[7]"
    assert payload["voo_in"] == "TP1234" and payload["id_local_out"] == "1"
    assert payload["source"] == "5" and "agency_id" not in payload  # origem WhatsApp; sem agência


def test_never_confirms_above_accepted_price(w2r):
    client, fake = w2r
    fake.extra_on_create = 12.5
    p, r = dates()
    with pytest.raises(RentalsConflict, match="Preço alterado"):
        client.create_reservation("1", "1", p, r, "1", [], CustomerData("A", "B", "a@b.pt", "+351900"), 130.0, "k1")
    assert [e for e, _ in fake.calls][-1] == "booking/cancelBooking"
    assert all(b["status"] != "Confirmed" for b in fake.bookings.values())


def test_retry_after_confirm_failure_does_not_create_twice(w2r):
    client, fake = w2r
    p, r = dates()
    original = fake.booking_confirmBooking
    fake.booking_confirmBooking = lambda b: httpx.Response(503, json={"status": 503})
    c = CustomerData("A", "B", "a@b.pt", "+351900")
    with pytest.raises(Exception):
        client.create_reservation("1", "1", p, r, "1", [], c, 130.0, "same-key")
    fake.booking_confirmBooking = original
    res = client.create_reservation("1", "1", p, r, "1", [], c, 130.0, "same-key")
    assert res.status == "confirmed"
    assert [e for e, _ in fake.calls].count("booking/createBookingMinified") == 1


def test_engine_end_to_end_with_way2rentals(db, w2r, monkeypatch):
    from app.config import Settings
    from app.engine import tools as t
    client, fake = w2r
    monkeypatch.setattr(t, "get_settings", lambda: Settings(rentals_test_customer_emails=("teste@godrive.pt",)))
    conv = Conversation(channel="whatsapp", external_id="351900000077")
    db.add(conv)
    db.flush()
    ctx = ToolContext(db, conv, 1)
    p, r = dates()
    res, err = execute_tool(ctx, "search_offers", {"pickup_station": "1", "return_station": "1",
                                                   "pickup_datetime": p.strftime("%Y-%m-%dT%H:%M"),
                                                   "return_datetime": r.strftime("%Y-%m-%dT%H:%M")})
    assert not err, res
    offer = next(o for o in res["offers"] if o["category"] == "1")
    prep, err = execute_tool(ctx, "prepare_reservation", {"quote_id": offer["quote_id"], "first_name": "Teste",
                                                          "last_name": "GoDrive", "email": "teste@godrive.pt",
                                                          "phone": "+351910000000"})
    assert not err, prep
    ctx.turn = 2
    done, err = execute_tool(ctx, "confirm_reservation", {"pending_booking_id": prep["pending_booking_id"]})
    assert not err, done
    assert done["status"] == "confirmed" and done["reference"] == "500" and done["total_price"] == 130.0


def test_register_payment_uses_addpayment(w2r):
    client, fake = w2r
    p, r = dates()
    res = client.create_reservation("1", "1", p, r, "1", [], CustomerData("A", "B", "a@b.pt", "+351900"), 130.0, "pay-1")
    with pytest.raises(Exception, match="W2R_PAYMENT_TYPE"):
        client.register_payment(res.reference, 130.0, "TX1")
    client.payment_type, client.payment_mode = 3, 4
    client.register_payment(res.reference, 130.0, "REDUNIQ TX1")
    paid = fake.bookings[res.reference]["paid"]
    assert paid["paymentType"] == "3" and paid["value"] == "130.0" and paid["reference"] == "REDUNIQ TX1"
