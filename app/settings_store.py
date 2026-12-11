"""Configurações editáveis no painel, com valores por omissão."""
from __future__ import annotations

import copy

from sqlalchemy.orm import Session

from app.audit import log_event
from app.models import Setting

DEFAULTS: dict = {
    "assistant_name": "GoDrive AI",
    "extra_instructions": (
        "Sê cordial, objetivo e orientado para a reserva. Sugere o seguro sem franquia (SCDW) "
        "quando o cliente mostrar preocupação com a caução ou franquia."
    ),
    "faq": [
        {"q": "Que documentos preciso para levantar a viatura?",
         "a": "Carta de condução válida, documento de identificação e cartão de crédito em nome do condutor principal."},
        {"q": "Posso pagar a caução com cartão de débito?",
         "a": "Depende das condições em vigor — confirmar com a equipa. (Editar esta resposta no painel.)"},
    ],
    "commercial_notes": "Campanhas ativas: nenhuma. (Editar no painel.)",
    "business_hours": "Atendimento humano: segunda a sexta, 09:00-19:00 (hora de Lisboa).",
    "human_transfer_phone": "",
    "station_notes": {},
    "stations_info": "Estações e pontos de entrega: (preencher no painel — moradas, horários, indicações do shuttle).",
    "quote_response_time": "Um colega envia-lhe a proposta por aqui o mais rapidamente possível, dentro do horário de atendimento.",
    "booking_url": "",
    "payment_deadline_hours": 48,
    "confirmation_email_notes": (
        "Pagamento: no levantamento da viatura.\n"
        "Traga: carta de condução válida, documento de identificação e cartão de crédito do condutor principal.\n"
        "(Editar este texto no painel: condições, caução, combustível, cancelamento, contactos.)"
    ),
    "recording_notice": {
        "pt": "Esta chamada é atendida por um assistente virtual da GoDrive e pode ser gravada para fins de qualidade e registo da reserva.",
        "en": "This call is handled by GoDrive's virtual assistant and may be recorded for quality and booking records.",
    },
    "features": {
        "webchat": True,
        "whatsapp": True,
        "voice": True,
        "modify_reservations": False,
        "extend_rentals": False,
        "payment_links": False,
        "confirmation_email": True,
        "followups": False,
    },
}

EDITABLE_KEYS = list(DEFAULTS.keys())


def get_setting(db: Session, key: str):
    row = db.get(Setting, key)
    if row is None:
        return copy.deepcopy(DEFAULTS.get(key))
    if key == "features" and isinstance(row.value, dict):
        merged = copy.deepcopy(DEFAULTS["features"])
        merged.update(row.value)
        return merged
    return row.value


def set_setting(db: Session, key: str, value, actor: str) -> None:
    if key not in DEFAULTS:
        raise KeyError(key)
    row = db.get(Setting, key)
    old = row.value if row else None
    if row is None:
        db.add(Setting(key=key, value=value, updated_by=actor))
    else:
        row.value = value
        row.updated_by = actor
    log_event(db, "audit", actor, f"setting:{key}", {"old": old, "new": value})
    db.commit()


def feature_enabled(db: Session, name: str) -> bool:
    return bool(get_setting(db, "features").get(name, False))
