"""Integração com o Way2Rentals — API v2.0 (documentação "Way2Rentals_api_brookers (2026-09).pdf").

Pontos da documentação e do suporte (email de 10/12/2026) que moldam este código:
- Todos os pedidos são POST; a resposta é {"status","info","data","uidx"}.
- Autenticação CHAP: /auth/login (cabeçalho username) devolve um "challenge";
  auth-token = SHA256(challenge + SHA256(password) + secret). Válido 24 h e só para o IP que o pediu.
  Os IPs têm de estar na lista branca do Way2Rentals.
- Corpo dos pedidos: SÓ formulário (x-www-form-urlencoded); confirmado pelo suporte a 11/12/2026.
- Origem: campo "source" com o id da origem. Pagamentos posteriores: booking/addPayment.
- "Estações" para efeitos de reserva = locais (getLocals: id_local, designation, id_estacao, horários).
  Não há coordenadas nem moradas nos locais — vêm da configuração da GoDrive no painel.
- Preço: getAvailabilityByGroup devolve, por grupo e por variante de preço (price_id: 0 = "Default",
  outras ex.: "Zero Excess"), o preço com IVA e as taxas automáticas (additional_booking_values).
  Extras e seguros consultam-se à parte. O total final vem na criação da reserva (valueTotal).
- Reserva em 2 passos: createBookingMinified (não bloqueia disponibilidade; expira em 72 h)
  -> confirmBooking (devolve o estado "Confirmed"). Não há chave de idempotência.
- Sem webhooks, sem link de pagamento, sem prolongamento de alugueres em curso.

Códigos usados no resto da aplicação:
- Estação: str(id_local).
- Categoria: "<vehicle_group_id>" para o preço base, "<vehicle_group_id>-<price_id>" para variantes.
- Extras: "E<id>" (getExtras) e seguros "S<id>" (getInsurances).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import threading
import time
from datetime import date, datetime, timedelta

import httpx

from app.rentals.base import (
    Category,
    CustomerData,
    Extra,
    Offer,
    PriceLine,
    RentalsClient,
    RentalsConflict,
    RentalsError,
    RentalsUnavailable,
    ReservationInfo,
    ReservationResult,
    Station,
)

logger = logging.getLogger("godrive.way2rentals")
DAY_KEYS = [("seg", "seg"), ("ter", "ter"), ("qua", "qua"), ("qui", "qui"), ("sex", "sex"), ("sab", "sáb"), ("dom", "dom")]
CACHE_SECONDS = 6 * 3600
TOKEN_SECONDS = 23 * 3600  # o token vale 24 h; renova-se uma hora antes


def make_auth_token(challenge: str, password: str, secret: str) -> str:
    """auth-token = SHA256(challenge + SHA256(password) + secret), tal como na documentação."""
    pw_hash = hashlib.sha256(password.encode()).hexdigest()
    return hashlib.sha256((challenge + pw_hash + secret).encode()).hexdigest()


def _f(value, default: float = 0.0) -> float:
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return default


def _charge(cost_type, cost, cost_min, cost_max, days: int) -> float:
    """Regras de custo da documentação: tipo 1 = por dia (com mínimo/máximo), tipo 2 = por contrato."""
    cost = _f(cost)
    if str(cost_type) == "1":
        total = cost * days
        if _f(cost_max) > 0:
            total = min(total, _f(cost_max))
        if _f(cost_min) > 0 and total < _f(cost_min):
            total = _f(cost_min)
        return round(total, 2)
    return round(cost, 2)


def _hours_text(working_hours: dict | None) -> str:
    if not isinstance(working_hours, dict):
        return ""
    parts = []
    for key, label in DAY_KEYS:
        slots = working_hours.get(key) or []
        txt = ", ".join(f"{s.get('begin')}-{s.get('end')}" for s in slots if isinstance(s, dict))
        parts.append(f"{label} {txt or 'fechado'}")
    return "; ".join(parts)


class Way2RentalsClient(RentalsClient):
    name = "way2rentals"

    def __init__(self, base_url: str, username: str, password: str, secret: str, rent_id: int,
                 agency_id: int | None = None, pay_on_arrival: bool = True, body_format: str = "form",
                 http: httpx.Client | None = None, origin_label: str = "GoDrive AI",
                 sources: dict | None = None, payment_type: int | None = None, payment_mode: int | None = None):
        if not (base_url and username and password and secret and rent_id):
            raise RentalsUnavailable("Credenciais do Way2Rentals incompletas (ver .env).")
        self.base_url = base_url.rstrip("/")
        self.username, self._password, self._secret = username, password, secret
        self.rent_id = int(rent_id)
        self.agency_id = agency_id
        self.poa = pay_on_arrival
        self.body_format = body_format
        self.origin_label = origin_label
        self.sources = sources or {"whatsapp": 5, "voice": 2, "webchat": 6}
        self.payment_type, self.payment_mode = payment_type, payment_mode
        self.http = http or httpx.Client(timeout=20)
        self._token: str | None = None
        self._token_at = 0.0
        self._lock = threading.Lock()
        self._cache: dict[str, tuple[float, object]] = {}
        self._held: dict[str, str] = {}  # idempotency_key -> id de reserva criada e ainda não confirmada

    # ---------------- transporte ----------------
    def _login(self) -> str:
        r = self.http.post(f"{self.base_url}/auth/login", headers={"username": self.username})
        data = self._unwrap(r, "auth/login")
        if not isinstance(data, str) or not data:
            raise RentalsUnavailable("Way2Rentals: resposta de login inválida.")
        return make_auth_token(data, self._password, self._secret)

    def _auth_headers(self, force: bool = False) -> dict:
        with self._lock:
            if force or not self._token or time.time() - self._token_at > TOKEN_SECONDS:
                self._token, self._token_at = self._login(), time.time()
            return {"username": self.username, "auth-token": self._token}

    @staticmethod
    def _unwrap(r: httpx.Response, endpoint: str):
        if r.status_code in (401, 403):
            raise PermissionError(endpoint)
        if r.status_code >= 500:
            raise RentalsUnavailable(f"Way2Rentals indisponível ({r.status_code}) em {endpoint}.")
        try:
            body = r.json()
        except ValueError as exc:
            raise RentalsUnavailable(f"Way2Rentals: resposta não-JSON em {endpoint}.") from exc
        status = int(body.get("status", r.status_code) or 0) if isinstance(body, dict) else r.status_code
        if status in (401, 403):
            raise PermissionError(endpoint)
        if r.status_code != 200 or status != 200:
            info = body.get("info") if isinstance(body, dict) else ""
            raise RentalsConflict(f"Way2Rentals recusou o pedido {endpoint} ({status}): {info} "
                                  f"[uidx {body.get('uidx') if isinstance(body, dict) else '-'}]")
        return body.get("data")

    def _post(self, endpoint: str, payload: dict | None = None):
        payload = {"rentid": self.rent_id, **(payload or {})}
        for attempt in (0, 1):
            headers = self._auth_headers(force=attempt == 1)
            try:
                if self.body_format == "form":
                    flat = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in payload.items()}
                    r = self.http.post(f"{self.base_url}/{endpoint}", headers=headers, data=flat)
                else:
                    r = self.http.post(f"{self.base_url}/{endpoint}", headers=headers, json=payload)
            except httpx.HTTPError as exc:
                raise RentalsUnavailable(f"Sem ligação ao Way2Rentals ({endpoint}).") from exc
            try:
                return self._unwrap(r, endpoint)
            except PermissionError:
                if attempt == 1:
                    raise RentalsUnavailable("Way2Rentals: autenticação recusada (credenciais ou IP).")
        return None  # pragma: no cover

    def _cached(self, key: str, fn):
        hit = self._cache.get(key)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        value = fn()
        self._cache[key] = (time.time(), value)
        return value

    # ---------------- dados de referência ----------------
    def _locals(self) -> list[dict]:
        return self._cached("locals", lambda: self._post("rents/getLocals") or [])

    def _local(self, code: str) -> dict:
        for loc in self._locals():
            if str(loc.get("id_local")) == str(code):
                if str(loc.get("is_available", "1")) != "1":
                    raise RentalsConflict(f"O local {loc.get('designation')} não está disponível.")
                return loc
        raise RentalsConflict(f"Estação desconhecida: {code}")

    def _groups(self) -> list[dict]:
        return self._cached("groups", lambda: self._post("vehicles/getGroups") or [])

    def health(self) -> bool:
        try:
            self._auth_headers()
            return True
        except RentalsError:
            return False

    def list_stations(self) -> list[Station]:
        return [Station(code=str(loc.get("id_local")), name=str(loc.get("designation", "")).strip(),
                        address="", opening_hours=_hours_text(loc.get("working_hours")))
                for loc in self._locals() if str(loc.get("is_available", "1")) == "1"]

    def list_categories(self) -> list[Category]:
        return [Category(code=str(g.get("id")), name=str(g.get("description") or g.get("code") or ""),
                         example_models="", seats=0, transmission="", luggage="",
                         photo_url=g.get("file") or None) for g in self._groups()]

    def _extras_catalogue(self, group_id: str, pickup_at: datetime, return_at: datetime, local: dict) -> list[dict]:
        common = {"vehicleGroup": int(group_id), "dateStart": pickup_at.strftime("%Y-%m-%d"),
                  "dateEnd": return_at.strftime("%Y-%m-%d"), "startHour": pickup_at.strftime("%H:%M"),
                  "endHour": return_at.strftime("%H:%M")}
        extras = self._post("vehicles/getExtras", {**common, "stationId": int(local.get("id_estacao"))}) or []
        ins = self._post("vehicles/getInsurances", {
            "vehicle_group_id": int(group_id), "dateStart": common["dateStart"], "dateEnd": common["dateEnd"],
            "startHour": common["startHour"], "endHour": common["endHour"],
            "local_out_id": int(local.get("id_local"))}) or []
        items = [{**e, "code": f"E{e.get('id')}"} for e in extras]
        items += [{**i, "code": f"S{i.get('id')}"} for i in ins]
        return items

    def list_extras(self) -> list[Extra]:
        """Catálogo indicativo (o Way2Rentals exige grupo, datas e estação para dar extras)."""
        locs, groups = self._locals(), self._groups()
        if not locs or not groups:
            return []
        start = datetime.combine(date.today() + timedelta(days=7), datetime.min.time()).replace(hour=10)

        def build():
            items = self._extras_catalogue(str(groups[0].get("id")), start, start + timedelta(days=3), locs[0])
            return [Extra(code=i["code"], name=str(i.get("name", "")),
                          price_per_day=_f(i.get("cost")) if str(i.get("cost_type")) == "1" else 0.0,
                          max_price=_f(i.get("cost_max")) or None) for i in items]
        return self._cached("extras", build)

    def get_rental_conditions(self) -> dict:
        return {"nota": "O Way2Rentals não devolve o texto das condições nem a caução: "
                        "usar as perguntas frequentes e notas comerciais definidas no painel.",
                "franquia": "indicada por categoria em cada oferta (campo excess)."}

    # ---------------- preços e disponibilidade ----------------
    def get_offers(self, pickup_station, return_station, pickup_at, return_at, extras=None, category_code=None):
        out_loc, in_loc = self._local(pickup_station), self._local(return_station)
        if return_at <= pickup_at:
            raise RentalsConflict("A data de devolução tem de ser posterior ao levantamento.")
        group_filter, price_filter = None, None
        if category_code:
            group_filter, _, price_filter = str(category_code).partition("-")
        payload = {"dateStart": pickup_at.strftime("%Y-%m-%d"), "timeStart": pickup_at.strftime("%H:%M"),
                   "dateEnd": return_at.strftime("%Y-%m-%d"), "timeEnd": return_at.strftime("%H:%M"),
                   "localid": int(out_loc["id_local"]), "localid_in": int(in_loc["id_local"])}
        if group_filter:
            payload["vehicleGroup"] = int(group_filter)
        rows = self._post("availability/getAvailabilityByGroup", payload) or []
        extras = [e.upper() for e in (extras or [])]
        catalogues: dict[str, list[dict]] = {}
        offers = []
        for row in rows:
            gid, pid = str(row.get("vehicle_group_id")), str(row.get("price_id", 0) or 0)
            code = gid if pid == "0" else f"{gid}-{pid}"
            if price_filter is not None and category_code and code != category_code:
                continue
            feats = row.get("model_features") or {}
            booking, value = row.get("booking") or {}, row.get("booking_value") or {}
            days = int(booking.get("num_days") or max(1, math.ceil((return_at - pickup_at).total_seconds() / 86400)))
            base = _f(value.get("price_with_vat_poa") if self.poa and value.get("price_with_vat_poa") is not None
                      else value.get("price_with_vat"))
            label = str(row.get("price_description") or "Default")
            lines = [PriceLine(f"Aluguer {days} dia(s){'' if label == 'Default' else ' — ' + label}", base)]
            for item in row.get("additional_booking_values") or []:
                lines.append(PriceLine(str(item.get("item_name", "Taxa")), _f(item.get("price_with_vat"))))
            if extras:
                if gid not in catalogues:
                    catalogues[gid] = self._extras_catalogue(gid, pickup_at, return_at, out_loc)
                for code_x in extras:
                    item = next((i for i in catalogues[gid] if i["code"] == code_x), None)
                    if item is None:
                        raise RentalsConflict(f"Serviço adicional desconhecido para este grupo: {code_x}")
                    lines.append(PriceLine(str(item.get("name", code_x)),
                                           _charge(item.get("cost_type"), item.get("cost"), item.get("cost_min"),
                                                   item.get("cost_max"), days)))
            seats = int(_f(feats.get("capacity"))) if feats.get("capacity") else 0
            category = Category(code=code, name=f"{row.get('vehicle_group_cod') or ''} {'' if label == 'Default' else '(' + label + ')'}".strip(),
                                example_models=str(row.get("vehicle_group") or ""), seats=seats,
                                transmission=str(feats.get("transmission") or ""), luggage="",
                                photo_url=feats.get("file") or None)
            offers.append(Offer(category=category, available=int(_f(row.get("qty_vehicles_availabe"))) > 0,
                                total_price=round(sum(line.amount for line in lines), 2),
                                currency=str(value.get("currency") or "EUR"), lines=lines,
                                deposit=0.0, excess=_f(feats.get("excess")), mileage="ver condições",
                                rentals_quote_ref=None))
        return offers

    # ---------------- reservas ----------------
    def _booking_payload(self, pickup_station, return_station, pickup_at, return_at, category_code, extras,
                         customer: CustomerData, idempotency_key: str, channel: str | None = None) -> dict:
        gid, _, pid = str(category_code).partition("-")
        extra_ids = [e[1:] for e in extras if e.upper().startswith("E")]
        ins_ids = [e[1:] for e in extras if e.upper().startswith("S")]
        if len(ins_ids) > 1:
            raise RentalsConflict("O Way2Rentals só aceita um seguro por reserva.")
        p = {"date_start": pickup_at.strftime("%Y-%m-%d"), "time_start": pickup_at.strftime("%H:%M"),
             "date_end": return_at.strftime("%Y-%m-%d"), "time_end": return_at.strftime("%H:%M"),
             "vehicle_group": int(gid), "id_local_out": int(pickup_station), "id_local_in": int(return_station),
             "driver_name": customer.first_name[:100], "driver_surname": customer.last_name[:100],
             "driver_email": customer.email[:50], "driver_mobile_number": customer.phone[:150],
             "voucher": f"GDAI-{idempotency_key[:15]}",
             "observations": f"Reserva criada pelo {self.origin_label}."[:1000],
             "poa": 1 if self.poa else 0}
        if pid:
            p["price_id"] = int(pid)
        # Suporte (11/12/2026): texto com lista JSON de ids, ex. "[3,5]"; unidades repetem o id.
        if extra_ids:
            p["vehicle_extras"] = json.dumps([int(x) for x in extra_ids])
        if ins_ids:
            p["vehicle_insurances"] = json.dumps([int(ins_ids[0])])
        if customer.flight_number:
            p["voo_in"] = customer.flight_number[:100]
        if self.agency_id:  # suporte recomenda NÃO usar agência (fatura iria para a agência)
            p["agency_id"] = int(self.agency_id)
        if channel and self.sources.get(channel):
            p["source"] = int(self.sources[channel])
        return p

    def create_reservation(self, pickup_station, return_station, pickup_at, return_at, category_code, extras,
                           customer, expected_total, idempotency_key, channel=None):
        # Passo 1 — criar (não bloqueia disponibilidade; expira sozinha em 72 h se não for confirmada).
        booking_id = self._held.get(idempotency_key)
        if booking_id is None:
            data = self._post("booking/createBookingMinified", self._booking_payload(
                pickup_station, return_station, pickup_at, return_at, category_code, extras, customer,
                idempotency_key, channel))
            booking_id = str((data or {}).get("id") or "")
            if not booking_id:
                raise RentalsConflict("Way2Rentals não devolveu o id da reserva criada.")
            total = _f((data or {}).get("valueTotal"))
            # Garantia: nunca confirmar acima do valor que o cliente aceitou.
            if total > expected_total + 0.009:
                self._safe_cancel(booking_id)
                raise RentalsConflict(f"Preço alterado: o cliente aceitou {expected_total:.2f} EUR e o "
                                      f"Way2Rentals calculou {total:.2f} EUR.")
            self._held[idempotency_key] = booking_id
        # Passo 2 — confirmar apenas o id criado acima (recomendação do Way2Rentals contra duplicados).
        data = self._post("booking/confirmBooking", {"bookingid": int(booking_id), "payed": 0})
        status = str((data or {}).get("status", ""))
        self._held.pop(idempotency_key, None)
        return ReservationResult(
            reference=str((data or {}).get("id") or booking_id),
            status="confirmed" if status.lower() == "confirmed" else status.lower() or "unknown",
            total_price=_f((data or {}).get("valueTotal")), currency="EUR", raw={"status": status})

    def _safe_cancel(self, booking_id: str) -> None:
        try:
            self._post("booking/cancelBooking", {"bookingid": int(booking_id)})
        except RentalsError:
            logger.warning("Não foi possível anular a reserva não confirmada %s (expira em 72 h).", booking_id)

    def get_reservation(self, reference):
        try:
            data = self._post("booking/getBooking", {"bookingid": int(str(reference).strip())})
        except (ValueError, RentalsConflict):
            return None
        if not data:
            return None
        drivers = data.get("drivers") or [{}]
        main = next((d for d in drivers if str(d.get("primary_driver")) == "1"), drivers[0])
        fmt = "%Y-%m-%d %H:%M:%S"
        return ReservationInfo(
            reference=str(data.get("id")), status=str(data.get("status", "")).lower(),
            pickup_station=str((data.get("stationOut") or {}).get("name", "")),
            return_station=str((data.get("stationIn") or {}).get("name", "")),
            pickup_at=datetime.strptime(data["startDate"], fmt), return_at=datetime.strptime(data["endDate"], fmt),
            category_code=str(data.get("carGroupId", "")), total_price=_f(data.get("valueTotal")), currency="EUR",
            customer_last_name=str(main.get("surname") or main.get("last_name") or ""),
            customer_email=str(main.get("email") or ""))

    def register_payment(self, reference, amount, payment_reference):
        # Suporte (11/12/2026): booking/addPayment (confirmBooking dá erro numa reserva já confirmada).
        if not (self.payment_type and self.payment_mode):
            raise RentalsUnavailable("Defina W2R_PAYMENT_TYPE e W2R_PAYMENT_MODE (ver booking/getPaymentTypes e "
                                     "booking/getPaymentModes) antes de registar pagamentos.")
        self._post("booking/addPayment", {"documentId": int(reference), "paymentType": int(self.payment_type),
                                          "paymentMode": int(self.payment_mode), "value": round(float(amount), 2),
                                          "reference": str(payment_reference)[:255]})

    def list_document_sources(self) -> list[dict]:
        return self._post("booking/getDocumentSources") or []

    def list_payment_types(self) -> list[dict]:
        return self._post("booking/getPaymentTypes") or []

    def list_payment_modes(self) -> list[dict]:
        return self._post("booking/getPaymentModes") or []

    def cancel_reservation(self, reference):
        self._post("booking/cancelBooking", {"bookingid": int(reference)})
