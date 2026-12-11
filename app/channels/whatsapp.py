"""WhatsApp Business Cloud API (Meta) — ligação direta, sem intermediários pagos."""
from __future__ import annotations

import logging

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy.exc import IntegrityError

from app.audit import log_event
from app.config import get_settings
from app.db import SessionLocal
from app.engine.agent import get_or_create_conversation, handle_message
from app.models import ProcessedInbound
from app.security import constant_time_equals, verify_meta_signature
from app.settings_store import feature_enabled

router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp"])
logger = logging.getLogger("godrive.whatsapp")

UNSUPPORTED = {
    "pt": "De momento só consigo ler mensagens de texto. Pode escrever o seu pedido?",
    "en": "For now I can only read text messages. Could you type your request?",
}


class WhatsAppSender:
    """Envio de mensagens. Em testes é substituído por um duplo que só regista."""

    def __init__(self):
        self.sent: list[dict] = []

    def _post(self, payload: dict) -> None:
        s = get_settings()
        if not (s.whatsapp_access_token and s.whatsapp_phone_number_id):
            logger.warning("WhatsApp não configurado — mensagem não enviada: %s", payload.get("type"))
            self.sent.append(payload)
            return
        url = f"https://graph.facebook.com/{s.whatsapp_graph_version}/{s.whatsapp_phone_number_id}/messages"
        r = httpx.post(url, json=payload, timeout=15,
                       headers={"Authorization": f"Bearer {s.whatsapp_access_token}"})
        if r.status_code >= 300:
            raise RuntimeError(f"WhatsApp API {r.status_code}: {r.text[:300]}")
        self.sent.append(payload)

    def send_text(self, to: str, text: str) -> None:
        self._post({"messaging_product": "whatsapp", "to": to, "type": "text",
                    "text": {"body": text[:4096], "preview_url": False}})

    def send_location(self, to: str, lat: float, lng: float, name: str, address: str) -> None:
        self._post({"messaging_product": "whatsapp", "to": to, "type": "location",
                    "location": {"latitude": lat, "longitude": lng, "name": name, "address": address}})


sender = WhatsAppSender()


@router.get("")
def verify(request: Request):
    """Verificação inicial do webhook pela Meta."""
    p = request.query_params
    if p.get("hub.mode") == "subscribe" and constant_time_equals(p.get("hub.verify_token"),
                                                                 get_settings().whatsapp_verify_token):
        return Response(content=p.get("hub.challenge", ""), media_type="text/plain")
    raise HTTPException(403, "Token de verificação inválido.")


@router.post("")
async def receive(request: Request, background: BackgroundTasks):
    body = await request.body()
    if not verify_meta_signature(get_settings().whatsapp_app_secret or "", body,
                                 request.headers.get("X-Hub-Signature-256")):
        db = SessionLocal()
        log_event(db, "security", "whatsapp", "invalid_signature", commit=True)
        db.close()
        raise HTTPException(401, "Assinatura inválida.")
    payload = await request.json()
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {}) or {}
            for msg in value.get("messages", []) or []:
                background.add_task(process_inbound, msg)
            # Coexistência: mensagens enviadas por um colega pela app WhatsApp Business no telemóvel.
            # (Formato a validar com a conta real.)
            for echo in value.get("message_echoes", []) or []:
                background.add_task(process_app_echo, echo)
    return {"ok": True}  # responder depressa; o processamento continua em segundo plano


def process_inbound(msg: dict) -> None:
    db = SessionLocal()
    try:
        if not feature_enabled(db, "whatsapp"):
            return
        try:  # idempotência: a Meta pode reenviar a mesma mensagem
            db.add(ProcessedInbound(external_message_id=msg["id"]))
            db.commit()
        except IntegrityError:
            db.rollback()
            return
        wa_from = msg["from"]
        conv = get_or_create_conversation(db, "whatsapp", wa_from)
        referral = msg.get("referral") or {}
        if referral and not conv.source:  # conversa iniciada num anúncio Click-to-WhatsApp
            conv.source = f"anúncio {referral.get('source_id', '')} {referral.get('headline', '')}".strip()[:300]
        mtype = msg.get("type")
        if mtype == "text":
            text = msg["text"]["body"]
        elif mtype == "interactive":
            inter = msg.get("interactive", {})
            text = (inter.get("button_reply") or inter.get("list_reply") or {}).get("title", "")
        elif mtype == "location":
            loc = msg["location"]
            text = f"[O cliente partilhou uma localização: {loc.get('latitude')}, {loc.get('longitude')}]"
        else:
            # Áudio: a transcrição exige um serviço de voz-para-texto (ver PROJECT_STATUS — pendente)
            db.commit()
            sender.send_text(wa_from, UNSUPPORTED["pt" if (conv.language or "pt") == "pt" else "en"])
            return
        reply = handle_message(db, conv, text)
        for action in reply.actions:
            if action["type"] == "location" and action.get("latitude") is not None:
                sender.send_location(wa_from, action["latitude"], action["longitude"], action["name"], action["address"])
        if reply.text:
            sender.send_text(wa_from, reply.text)
    except Exception as exc:
        logger.exception("Erro a processar mensagem WhatsApp")
        db.rollback()
        log_event(db, "integration_error", "whatsapp", "process_inbound", {"error": str(exc)[:500]}, commit=True)
    finally:
        db.close()


def process_app_echo(echo: dict) -> None:
    """Um colega respondeu pela app no telemóvel: regista e o assistente deixa de responder nessa conversa."""
    from app.models import Message

    db = SessionLocal()
    try:
        customer = echo.get("to")
        if not customer:
            return
        conv = get_or_create_conversation(db, "whatsapp", customer)
        body = (echo.get("text") or {}).get("body") or f"[{echo.get('type', 'mensagem')} enviada pela app]"
        db.add(Message(conversation_id=conv.id, role="human_agent", content=body[:4000], turn=conv.turn_count))
        if conv.status != "human":
            conv.status = "human"
            log_event(db, "audit", "whatsapp_app", "human_took_over_from_app", {"conversation": conv.id})
        db.commit()
    except Exception as exc:
        db.rollback()
        log_event(db, "integration_error", "whatsapp", "process_app_echo", {"error": str(exc)[:500]}, commit=True)
    finally:
        db.close()
