"""Ferramentas que a IA pode usar — e as regras de negócio que as protegem.

Princípios:
- A IA nunca define preços: só consulta cotações guardadas no servidor (quote_id).
- Criar uma reserva exige dois passos (preparar -> confirmar) e uma mensagem do cliente entre eles.
- Antes de criar, o preço e a disponibilidade são revalidados no Rentals.
- Chave de idempotência + restrições na base de dados impedem reservas duplicadas.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import log_event
from app.config import get_settings
from app.models import Conversation, Handover, PendingBooking, Quote, QuoteRequest, Reservation, utcnow
from app.rentals.base import CustomerData, RentalsConflict, RentalsError
from app.rentals.factory import get_rentals
from app.settings_store import feature_enabled, get_setting

LISBON = ZoneInfo("Europe/Lisbon")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9 ()-]{7,20}$")
MAX_RENTAL_DAYS = 90
MAX_ADVANCE_DAYS = 550


@dataclass
class ToolContext:
    db: Session
    conversation: Conversation
    turn: int
    actions: list[dict] = field(default_factory=list)  # ações para o canal (ex.: enviar localização)


class ToolError(Exception):
    pass


def now_lisbon() -> datetime:
    return datetime.now(LISBON).replace(tzinfo=None)


def _parse_dt(value: str, label: str) -> datetime:
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise ToolError(f"{label} inválida: use o formato AAAA-MM-DDTHH:MM.") from exc
    if dt.tzinfo is not None:
        dt = dt.astimezone(LISBON).replace(tzinfo=None)
    return dt


# ---------------- Definições (formato de ferramentas da API Anthropic) ----------------
TOOL_DEFINITIONS: list[dict] = [
    {
        "name": "list_stations",
        "description": "Lista as estações GoDrive com horários, morada, coordenadas e indicações do shuttle.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_rental_conditions",
        "description": "Condições de aluguer, serviços adicionais disponíveis, seguros, cauções e franquias.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "search_offers",
        "description": (
            "Consulta preços e disponibilidade REAIS no Rentals e devolve ofertas com quote_id. "
            "Usar sempre antes de falar de preços. Datas em hora local de Portugal, formato AAAA-MM-DDTHH:MM."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "pickup_station": {"type": "string", "description": "Código da estação de levantamento"},
                "return_station": {"type": "string", "description": "Código da estação de devolução"},
                "pickup_datetime": {"type": "string"},
                "return_datetime": {"type": "string"},
                "extras": {"type": "array", "items": {"type": "string"},
                           "description": "Códigos de serviços adicionais (opcional)"},
                "category_code": {"type": "string", "description": "Filtrar por categoria (opcional)"},
            },
            "required": ["pickup_station", "return_station", "pickup_datetime", "return_datetime"],
        },
    },
    {
        "name": "prepare_reservation",
        "description": (
            "Prepara uma reserva a partir de um quote_id e dos dados do cliente. NÃO cria a reserva: devolve um "
            "resumo que tens de ler ao cliente e pedir confirmação expressa. Só depois de o cliente confirmar "
            "numa nova mensagem podes chamar confirm_reservation."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "quote_id": {"type": "string"},
                "first_name": {"type": "string"},
                "last_name": {"type": "string"},
                "email": {"type": "string"},
                "phone": {"type": "string"},
                "country": {"type": "string"},
                "flight_number": {"type": "string"},
            },
            "required": ["quote_id", "first_name", "last_name", "email", "phone"],
        },
    },
    {
        "name": "confirm_reservation",
        "description": (
            "Cria a reserva no Rentals. Só usar depois de o cliente ter confirmado expressamente o resumo "
            "devolvido por prepare_reservation."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"pending_booking_id": {"type": "string"}},
            "required": ["pending_booking_id"],
        },
    },
    {
        "name": "lookup_reservation",
        "description": "Consulta uma reserva existente. Exige a referência e o email ou apelido do titular.",
        "input_schema": {
            "type": "object",
            "properties": {"reference": {"type": "string"}, "email_or_last_name": {"type": "string"}},
            "required": ["reference", "email_or_last_name"],
        },
    },
    {
        "name": "request_reservation_change",
        "description": "Pedido para alterar ou prolongar uma reserva existente.",
        "input_schema": {
            "type": "object",
            "properties": {"reference": {"type": "string"}, "change": {"type": "string"}},
            "required": ["reference", "change"],
        },
    },
    {
        "name": "send_station_location",
        "description": "Envia ao cliente a localização da estação / ponto de encontro do shuttle (WhatsApp).",
        "input_schema": {
            "type": "object",
            "properties": {"station_code": {"type": "string"}},
            "required": ["station_code"],
        },
    },
    {
        "name": "request_human",
        "description": (
            "Encaminha para um colaborador: reclamações, acidentes, avarias, pedidos fora das regras, cliente "
            "insatisfeito, pedido explícito de falar com uma pessoa, ou erro persistente do sistema."
        ),
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string"}, "urgency": {"type": "string", "enum": ["normal", "high"]}},
            "required": ["reason"],
        },
    },
    {
        "name": "record_outcome",
        "description": (
            "Regista o idioma do cliente e o resultado comercial. Chamar quando o idioma ficar claro e "
            "novamente no fim do atendimento."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "language": {"type": "string", "description": "Código ISO, ex.: pt, en, fr, es, de, it"},
                "outcome": {"type": "string", "enum": ["booked", "quote_only", "info", "lost", "handover"]},
                "lost_reason": {"type": "string",
                                "description": "Se não converteu: preço, sem disponibilidade, a comparar, etc."},
                "summary": {"type": "string", "description": "Resumo curto do atendimento"},
                "marketing_consent": {"type": "boolean",
                                      "description": "true só se o cliente aceitou expressamente ser recontactado"},
            },
        },
    },
]


QUOTE_REQUEST_TOOL = {
    "name": "register_quote_request",
    "description": (
        "Regista um pedido de orçamento para um colaborador responder com preço e disponibilidade. "
        "Usar quando já tiveres local e data/hora de levantamento e de devolução. Não dá preços."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "pickup_location": {"type": "string"},
            "return_location": {"type": "string"},
            "pickup_datetime": {"type": "string", "description": "AAAA-MM-DDTHH:MM, hora de Portugal"},
            "return_datetime": {"type": "string", "description": "AAAA-MM-DDTHH:MM, hora de Portugal"},
            "passengers": {"type": "integer"},
            "needs": {"type": "string", "description": "Caixa automática, cadeiras de criança, bagagem, voo, etc."},
            "customer_name": {"type": "string"},
            "email": {"type": "string"},
            "language": {"type": "string"},
        },
        "required": ["pickup_location", "return_location", "pickup_datetime", "return_datetime"],
    },
}
STATIONS_INFO_TOOL = {
    "name": "get_stations_info",
    "description": "Informação das estações/pontos de entrega definida pela GoDrive (moradas, horários, shuttle).",
    "input_schema": {"type": "object", "properties": {}},
}
LEAD_MODE_TOOLS = {"register_quote_request", "get_stations_info", "request_human", "record_outcome",
                   "request_reservation_change"}


def lead_mode() -> bool:
    """Sem ligação ao Rentals: o assistente recolhe pedidos de orçamento em vez de dar preços."""
    return get_rentals().name == "off"


def active_tools() -> list[dict]:
    if lead_mode():
        return [t for t in TOOL_DEFINITIONS + [QUOTE_REQUEST_TOOL, STATIONS_INFO_TOOL] if t["name"] in LEAD_MODE_TOOLS]
    return TOOL_DEFINITIONS


# ---------------- Implementações ----------------
def _list_stations(ctx: ToolContext, _: dict) -> dict:
    return {"stations": [s.__dict__ for s in get_rentals().list_stations()]}


def _conditions(ctx: ToolContext, _: dict) -> dict:
    r = get_rentals()
    return {
        "conditions": r.get_rental_conditions(),
        "extras": [e.__dict__ for e in r.list_extras()],
        "categories": [c.__dict__ for c in r.list_categories()],
    }


def _search_offers(ctx: ToolContext, args: dict) -> dict:
    pickup_at = _parse_dt(args["pickup_datetime"], "Data de levantamento")
    return_at = _parse_dt(args["return_datetime"], "Data de devolução")
    now = now_lisbon()
    if pickup_at < now - timedelta(minutes=5):
        raise ToolError("A data de levantamento já passou.")
    if return_at <= pickup_at:
        raise ToolError("A devolução tem de ser posterior ao levantamento.")
    if (return_at - pickup_at).days > MAX_RENTAL_DAYS:
        raise ToolError(f"Alugueres com mais de {MAX_RENTAL_DAYS} dias exigem um colaborador.")
    if (pickup_at - now).days > MAX_ADVANCE_DAYS:
        raise ToolError("Data demasiado distante para reservar.")
    pickup, ret = args["pickup_station"].upper(), args["return_station"].upper()
    extras = [e.upper() for e in args.get("extras") or []]
    offers = get_rentals().get_offers(pickup, ret, pickup_at, return_at, extras, args.get("category_code"))
    ttl = get_settings().quote_ttl_minutes
    result = []
    for o in offers:
        item = {
            "category": o.category.code, "name": o.category.name, "models": o.category.example_models,
            "seats": o.category.seats, "transmission": o.category.transmission, "luggage": o.category.luggage,
            "available": o.available,
        }
        if o.available:
            q = Quote(
                conversation_id=ctx.conversation.id, pickup_station=pickup, return_station=ret,
                pickup_at=pickup_at, return_at=return_at, category_code=o.category.code, extras=extras,
                total_price=o.total_price, currency=o.currency,
                breakdown={"lines": [line.__dict__ for line in o.lines], "deposit": o.deposit,
                           "category_name": f"{o.category.name} — {o.category.example_models}".strip(" —"),
                           "excess": o.excess, "mileage": o.mileage},
                rentals_quote_ref=o.rentals_quote_ref, expires_at=utcnow() + timedelta(minutes=ttl),
            )
            ctx.db.add(q)
            ctx.db.flush()
            item.update({"quote_id": q.id, "total_price": o.total_price, "currency": o.currency,
                         "price_lines": [line.__dict__ for line in o.lines], "deposit": o.deposit,
                         "excess": o.excess, "mileage": o.mileage})
        result.append(item)
    if ctx.conversation.outcome is None:
        ctx.conversation.outcome = "quote_only"
    return {"offers": result, "quote_valid_minutes": ttl}


def _load_quote(ctx: ToolContext, quote_id: str) -> Quote:
    q = ctx.db.get(Quote, quote_id)
    if q is None or q.conversation_id != ctx.conversation.id:
        raise ToolError("Cotação inexistente. Faz uma nova pesquisa com search_offers.")
    if q.expires_at < utcnow():
        raise ToolError("Cotação expirada. Faz uma nova pesquisa com search_offers.")
    return q


def _prepare(ctx: ToolContext, args: dict) -> dict:
    q = _load_quote(ctx, args["quote_id"])
    email = args["email"].strip().lower()
    phone = args["phone"].strip()
    if not EMAIL_RE.match(email):
        raise ToolError("Email inválido — pede ao cliente para o confirmar.")
    if not PHONE_RE.match(phone):
        raise ToolError("Telefone inválido — pede ao cliente para o confirmar.")
    for f in ("first_name", "last_name"):
        if not args[f].strip() or len(args[f]) > 100:
            raise ToolError("Nome inválido.")
    # Proteção contra duplicados: mesmo cliente, mesma estação, datas sobrepostas
    dup = ctx.db.scalars(
        select(Reservation).where(
            Reservation.customer_email == email,
            Reservation.pickup_station == q.pickup_station,
            Reservation.pickup_at < q.return_at,
            Reservation.return_at > q.pickup_at,
        )
    ).first()
    customer = {k: (args.get(k) or "").strip() for k in
                ("first_name", "last_name", "phone", "country", "flight_number")}
    customer["email"] = email
    # cancela preparações anteriores desta conversa
    for old in ctx.db.scalars(select(PendingBooking).where(
            PendingBooking.conversation_id == ctx.conversation.id,
            PendingBooking.status == "awaiting_confirmation")):
        old.status = "cancelled"
    pb = PendingBooking(conversation_id=ctx.conversation.id, quote_id=q.id, customer=customer,
                        prepared_turn=ctx.turn)
    ctx.db.add(pb)
    ctx.db.flush()
    ctx.conversation.customer_name = f"{customer['first_name']} {customer['last_name']}"
    return {
        "pending_booking_id": pb.id,
        "summary_to_read_to_customer": {
            "pickup": f"{q.pickup_station} {q.pickup_at:%d/%m/%Y %H:%M}",
            "return": f"{q.return_station} {q.return_at:%d/%m/%Y %H:%M}",
            "category": q.category_code, "extras": q.extras,
            "total_price": q.total_price, "currency": q.currency,
            "deposit": q.breakdown.get("deposit"), "excess": q.breakdown.get("excess"),
            "customer": customer,
        },
        "possible_duplicate": (
            f"Já existe a reserva {dup.rentals_reference} deste cliente com datas sobrepostas. "
            "Confirma com o cliente se quer mesmo uma segunda reserva." if dup else None
        ),
        "next_step": "Lê o resumo e pede confirmação expressa. Só chama confirm_reservation depois de o cliente dizer que sim.",
    }


def _confirm(ctx: ToolContext, args: dict) -> dict:
    pb = ctx.db.get(PendingBooking, args["pending_booking_id"])
    if pb is None or pb.conversation_id != ctx.conversation.id:
        raise ToolError("Reserva preparada inexistente.")
    existing = ctx.db.scalars(select(Reservation).where(Reservation.pending_booking_id == pb.id)).first()
    if existing:
        return {"status": "already_confirmed", "reference": existing.rentals_reference}
    if pb.status != "awaiting_confirmation":
        raise ToolError(f"Esta reserva preparada está no estado '{pb.status}'. Prepara de novo.")
    if ctx.turn <= pb.prepared_turn:
        raise ToolError(
            "Bloqueado: o cliente ainda não confirmou. Lê o resumo e espera pela resposta do cliente."
        )
    q = _load_quote(ctx, pb.quote_id)
    rentals = get_rentals()
    s = get_settings()
    if rentals.name != "mock" and not s.rentals_allow_real_bookings \
            and pb.customer["email"] not in s.rentals_test_customer_emails:
        log_event(ctx.db, "security", "ai", "real_booking_blocked_test_phase", {"pending": pb.id})
        raise ToolError("Fase de testes: reservas reais desativadas. Pede desculpa e encaminha para um colaborador.")
    # Revalidação de preço e disponibilidade imediatamente antes de criar
    offers = rentals.get_offers(q.pickup_station, q.return_station, q.pickup_at, q.return_at,
                                q.extras, q.category_code)
    offer = next((o for o in offers if o.category.code == q.category_code), None)
    if offer is None or not offer.available:
        pb.status = "failed"
        raise ToolError("A categoria deixou de estar disponível. Faz nova pesquisa e propõe alternativas.")
    if abs(offer.total_price - q.total_price) > 0.009:
        pb.status = "failed"
        log_event(ctx.db, "booking", "ai", "price_changed",
                  {"quote": q.id, "old": q.total_price, "new": offer.total_price})
        raise ToolError(
            f"O preço mudou de {q.total_price} para {offer.total_price} {offer.currency}. "
            "Informa o cliente, faz nova pesquisa e pede nova confirmação."
        )
    c = pb.customer
    try:
        result = rentals.create_reservation(
            q.pickup_station, q.return_station, q.pickup_at, q.return_at, q.category_code, q.extras,
            CustomerData(c["first_name"], c["last_name"], c["email"], c["phone"], c.get("country"),
                         c.get("flight_number")),
            expected_total=q.total_price, idempotency_key=pb.idempotency_key,
            channel=ctx.conversation.channel,
        )
    except RentalsConflict as exc:
        pb.status = "failed"
        log_event(ctx.db, "integration_error", "rentals", "create_reservation_conflict", {"error": str(exc)})
        raise ToolError(f"O Rentals recusou a reserva: {exc}") from exc
    # Validar a resposta do sistema antes de confirmar ao cliente
    if not result.reference or result.status not in ("confirmed", "ok", "booked"):
        pb.status = "failed"
        log_event(ctx.db, "integration_error", "rentals", "invalid_confirmation", {"raw": result.raw})
        raise ToolError("O Rentals não devolveu uma confirmação válida. Encaminha para um colaborador.")
    if abs(result.total_price - q.total_price) > 0.009:
        log_event(ctx.db, "integration_error", "rentals", "confirmed_price_mismatch",
                  {"reference": result.reference, "quoted": q.total_price, "confirmed": result.total_price})
    pb.status = "confirmed"
    ctx.db.add(Reservation(
        conversation_id=ctx.conversation.id, pending_booking_id=pb.id, rentals_reference=result.reference,
        channel=ctx.conversation.channel, pickup_station=q.pickup_station, return_station=q.return_station,
        pickup_at=q.pickup_at, return_at=q.return_at, category_code=q.category_code,
        total_price=result.total_price, currency=result.currency, customer_email=c["email"],
        customer_name=f"{c['first_name']} {c['last_name']}",
    ))
    ctx.conversation.outcome = "booked"
    log_event(ctx.db, "booking", "ai", "reservation_created",
              {"reference": result.reference, "conversation": ctx.conversation.id})
    ctx.db.flush()
    from app.emailer import send_confirmation
    res_row = ctx.db.scalars(select(Reservation).where(Reservation.pending_booking_id == pb.id)).one()
    emailed = send_confirmation(ctx.db, res_row, actor="ai")
    out = {"status": "confirmed", "reference": result.reference, "total_price": result.total_price,
           "currency": result.currency, "confirmation_email_sent": emailed,
           "next_step": ("Dá a referência ao cliente e diz que enviámos a confirmação para " + c["email"] +
                         " (pedir para verificar o spam)." if emailed else
                         "Dá a referência ao cliente e diz que a confirmação por email será enviada pela equipa.")}
    if feature_enabled(ctx.db, "payment_links"):
        from app.payments import create_for_reservation
        res = ctx.db.scalars(select(Reservation).where(Reservation.pending_booking_id == pb.id)).one()
        pay = create_for_reservation(ctx.db, res)
        ctx.db.flush()
        out["payment"] = {"method": "link de pagamento seguro (Reduniq), pagamento total",
                          "deadline": pay.deadline.strftime("%d/%m/%Y %H:%M")}
        out["next_step"] = ("Dá a referência ao cliente. Explica que vai receber por esta conversa um link de "
                            "pagamento seguro para o pagamento total, a pagar até ao prazo indicado, e que sem "
                            "pagamento a reserva pode ser anulada. Nunca peças dados de cartão.")
    return out


def _lookup(ctx: ToolContext, args: dict) -> dict:
    info = get_rentals().get_reservation(args["reference"].strip().upper())
    key = args["email_or_last_name"].strip().lower()
    if info is None or key not in (info.customer_email.lower(), info.customer_last_name.lower()):
        return {"found": False, "message": "Não foi encontrada nenhuma reserva com esses dados."}
    return {"found": True, "reservation": {
        "reference": info.reference, "status": info.status, "pickup": f"{info.pickup_station} {info.pickup_at:%d/%m/%Y %H:%M}",
        "return": f"{info.return_station} {info.return_at:%d/%m/%Y %H:%M}", "category": info.category_code,
        "total_price": info.total_price, "currency": info.currency}}


def _change(ctx: ToolContext, args: dict) -> dict:
    if not (feature_enabled(ctx.db, "modify_reservations") or feature_enabled(ctx.db, "extend_rentals")):
        return _request_human(ctx, {"reason": f"Pedido de alteração da reserva {args['reference']}: {args['change']}"})
    # Alteração automática só será ativada depois de existir a API real e autorização da GoDrive.
    return _request_human(ctx, {"reason": f"Alteração (fluxo automático por implementar) {args['reference']}: {args['change']}"})


def _location(ctx: ToolContext, args: dict) -> dict:
    code = args["station_code"].upper()
    st = next((s for s in get_rentals().list_stations() if s.code == code), None)
    if st is None:
        raise ToolError("Estação desconhecida.")
    ctx.actions.append({"type": "location", "latitude": st.latitude, "longitude": st.longitude,
                        "name": st.name, "address": st.address})
    return {"sent": ctx.conversation.channel == "whatsapp", "station": st.name, "shuttle_info": st.shuttle_info,
            "note": "Noutros canais, descreve a localização por palavras."}


def _request_human(ctx: ToolContext, args: dict) -> dict:
    ctx.db.add(Handover(conversation_id=ctx.conversation.id, reason=args["reason"][:500],
                        urgency=args.get("urgency", "normal")))
    ctx.conversation.status = "human"
    if ctx.conversation.outcome in (None, "info"):
        ctx.conversation.outcome = "handover"
    ctx.actions.append({"type": "handover", "reason": args["reason"]})
    log_event(ctx.db, "audit", "ai", "handover", {"conversation": ctx.conversation.id, "reason": args["reason"]})
    return {"status": "handover_created",
            "next_step": "Informa o cliente de que um colaborador vai continuar o atendimento."}


def _record_outcome(ctx: ToolContext, args: dict) -> dict:
    conv = ctx.conversation
    if args.get("language"):
        conv.language = args["language"][:10].lower()
    if args.get("outcome") and conv.outcome != "booked":
        conv.outcome = args["outcome"]
    if args.get("lost_reason"):
        conv.lost_reason = args["lost_reason"][:200]
    if args.get("summary"):
        conv.summary = args["summary"][:2000]
    if "marketing_consent" in args:
        conv.marketing_consent = bool(args["marketing_consent"])
    return {"ok": True}


def _register_quote_request(ctx: ToolContext, args: dict) -> dict:
    pickup_at = _parse_dt(args["pickup_datetime"], "Data de levantamento")
    return_at = _parse_dt(args["return_datetime"], "Data de devolução")
    if pickup_at < now_lisbon() - timedelta(minutes=5):
        raise ToolError("A data de levantamento já passou.")
    if return_at <= pickup_at:
        raise ToolError("A devolução tem de ser posterior ao levantamento.")
    email = (args.get("email") or "").strip().lower()
    if email and not EMAIL_RE.match(email):
        raise ToolError("Email inválido — pede ao cliente para o confirmar.")
    conv = ctx.conversation
    contact = conv.external_id if conv.channel == "whatsapp" else ""
    contact = ", ".join(x for x in (("+" + contact) if contact else "", email) if x) or "sem contacto"
    passengers = args.get("passengers")
    qr = QuoteRequest(
        conversation_id=conv.id, channel=conv.channel, contact=contact[:200],
        customer_name=(args.get("customer_name") or "").strip()[:200] or None,
        pickup_location=args["pickup_location"].strip()[:200], return_location=args["return_location"].strip()[:200],
        pickup_at=pickup_at, return_at=return_at,
        passengers=int(passengers) if isinstance(passengers, (int, float)) and 0 < passengers < 100 else None,
        needs=(args.get("needs") or "").strip()[:2000] or None, language=(args.get("language") or conv.language),
    )
    ctx.db.add(qr)
    if qr.customer_name:
        conv.customer_name = qr.customer_name
    if conv.outcome is None:
        conv.outcome = "quote_only"
    log_event(ctx.db, "audit", "ai", "quote_request", {"conversation": conv.id})
    ctx.db.flush()
    return {"status": "registered", "request_id": qr.id,
            "tell_customer": get_setting(ctx.db, "quote_response_time"),
            "booking_url": get_setting(ctx.db, "booking_url") or None}


def _stations_info(ctx: ToolContext, _: dict) -> dict:
    return {"stations_info": get_setting(ctx.db, "stations_info"),
            "notes": get_setting(ctx.db, "station_notes") or {}}


_HANDLERS = {
    "register_quote_request": _register_quote_request,
    "get_stations_info": _stations_info,
    "list_stations": _list_stations,
    "get_rental_conditions": _conditions,
    "search_offers": _search_offers,
    "prepare_reservation": _prepare,
    "confirm_reservation": _confirm,
    "lookup_reservation": _lookup,
    "request_reservation_change": _change,
    "send_station_location": _location,
    "request_human": _request_human,
    "record_outcome": _record_outcome,
}


def execute_tool(ctx: ToolContext, name: str, args: Any) -> tuple[dict, bool]:
    """Executa uma ferramenta. Devolve (resultado, é_erro). Nunca lança exceções para o agente."""
    handler = _HANDLERS.get(name)
    if handler is not None and name not in {t["name"] for t in active_tools()}:
        handler = None  # ferramenta desativada neste modo
    if handler is None:
        return {"error": f"Ferramenta desconhecida: {name}"}, True
    if not isinstance(args, dict):
        return {"error": "Argumentos inválidos."}, True
    try:
        return handler(ctx, args), False
    except KeyError as exc:
        return {"error": f"Falta o campo obrigatório {exc}."}, True
    except ToolError as exc:
        return {"error": str(exc)}, True
    except RentalsError as exc:
        log_event(ctx.db, "integration_error", "rentals", name, {"error": str(exc)})
        return {"error": "O sistema de reservas não está disponível neste momento. "
                         "Pede desculpa e oferece encaminhamento para um colaborador."}, True
