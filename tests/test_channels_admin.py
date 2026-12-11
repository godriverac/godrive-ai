"""Canais (WhatsApp, voz, chat) e painel de administração, através de pedidos HTTP reais à aplicação."""
import hashlib
import hmac
import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.channels import whatsapp as wa
from app.db import SessionLocal
from app.engine import llm as llmmod
from app.engine.llm import ScriptedLLM
from app.main import create_app
from app.models import Conversation, User
from app.security import hash_password
from tests.helpers import text, tool


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def sign(body: bytes) -> str:
    return "sha256=" + hmac.new(b"wa-secret", body, hashlib.sha256).hexdigest()


def wa_payload(msg_id="wamid.1", body="Olá", sender="351911111111"):
    return json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"id": msg_id, "from": sender, "type": "text", "text": {"body": body}}]}}]}]}).encode()


# ---------- WhatsApp ----------
def test_whatsapp_verification(client):
    ok = client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "123"})
    assert ok.status_code == 200 and ok.text == "123"
    assert client.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "x"}).status_code == 403


def test_whatsapp_rejects_bad_signature(client):
    body = wa_payload()
    assert client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": "sha256=00"}).status_code == 401


def test_whatsapp_message_answered_once(client):
    wa.sender.sent.clear()
    llmmod.set_llm(ScriptedLLM([tool("send_station_location", {"station_code": "FAO"}), text("Aqui está a localização."),
                                text("não devia ser chamado")]))
    body = wa_payload()
    for _ in range(2):  # a Meta reenvia: a segunda não pode gerar resposta
        r = client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sign(body), "Content-Type": "application/json"})
        assert r.status_code == 200
    types = [m["type"] for m in wa.sender.sent]
    assert types == ["location", "text"]
    assert wa.sender.sent[1]["text"]["body"] == "Aqui está a localização."


def test_whatsapp_audio_gets_polite_reply(client):
    wa.sender.sent.clear()
    body = json.dumps({"entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid.audio", "from": "351922222222", "type": "audio", "audio": {"id": "x"}}]}}]}]}).encode()
    client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sign(body), "Content-Type": "application/json"})
    assert "texto" in wa.sender.sent[-1]["text"]["body"]


# ---------- Voz ----------
def test_voice_requires_secret(client):
    assert client.post("/voice/v1/chat/completions", json={"messages": []}).status_code == 401


def test_voice_custom_llm_non_stream_and_stream(client):
    llmmod.set_llm(ScriptedLLM([text("Bom dia, fala o assistente virtual da GoDrive. Em que posso ajudar?"),
                                text("Claro. Para que datas?")]))
    h = {"Authorization": "Bearer voice-secret"}
    r = client.post("/voice/v1/chat/completions", headers=h,
                    json={"model": "x", "call": {"id": "call-1"}, "messages": [{"role": "user", "content": "Olá"}]})
    assert r.status_code == 200 and "GoDrive" in r.json()["choices"][0]["message"]["content"]
    r = client.post("/voice/v1/chat/completions", headers=h, json={"stream": True, "call": {"id": "call-1"},
                                                                    "messages": [{"role": "user", "content": "Quero um carro"}]})
    chunks = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: {")]
    said = "".join(c["choices"][0]["delta"].get("content", "") for c in chunks)
    assert "Para que datas?" in said and r.text.strip().endswith("[DONE]")
    # fim de chamada: regista duração e resumo
    ev = client.post("/webhooks/voice/events", headers=h, json={"message": {
        "type": "end-of-call-report", "call": {"id": "call-1"}, "durationSeconds": 95, "summary": "Pedido de cotação"}})
    assert ev.status_code == 200
    db = SessionLocal()
    conv = db.scalars(select(Conversation).where(Conversation.external_id == "call-1")).one()
    assert conv.duration_seconds == 95 and conv.summary == "Pedido de cotação" and conv.turn_count == 2
    db.close()


# ---------- Chat do site ----------
def test_webchat(client):
    llmmod.set_llm(ScriptedLLM([text("Olá!")]))
    r = client.post("/api/chat", json={"session_id": "abcdefghijklmnop", "message": "Olá"})
    assert r.status_code == 200 and r.json()["reply"] == "Olá!"
    assert client.post("/api/chat", json={"session_id": "curto", "message": "x"}).status_code == 422


# ---------- Painel ----------
def csrf_of(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def login(client, email="admin@godrive.test", password="uma-palavra-passe-forte"):
    page = client.get("/admin/login")
    return client.post("/admin/login", data={"email": email, "password": password, "csrf": csrf_of(page.text)},
                       follow_redirects=False)


def test_admin_requires_login(client):
    r = client.get("/admin/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/admin/login"


def test_admin_login_dashboard_and_pages(client):
    assert login(client).status_code == 303
    r = client.get("/admin/")
    assert r.status_code == 200 and "Taxa de conversão" in r.text and "Rentals simulado" in r.text
    for path in ("/admin/conversations", "/admin/handovers", "/admin/reservations", "/admin/settings",
                 "/admin/events", "/admin/users", "/admin/test-chat"):
        assert client.get(path).status_code == 200, path


def test_admin_settings_edit_requires_csrf_and_is_applied(client):
    login(client)
    assert client.post("/admin/settings", data={"assistant_name": "X"}).status_code == 400
    page = client.get("/admin/settings")
    data = {"csrf": csrf_of(page.text), "assistant_name": "Sofia da GoDrive", "extra_instructions": "Sê breve.",
            "commercial_notes": "Promo inverno", "business_hours": "9-18", "human_transfer_phone": "+351210000000",
            "faq_q": ["Aceitam animais?"], "faq_a": ["Sim."], "feat_webchat": "on"}
    assert client.post("/admin/settings", data=data, follow_redirects=False).status_code == 303
    from app.engine.prompts import build_system_prompt
    from app.settings_store import feature_enabled
    db = SessionLocal()
    p = build_system_prompt(db, "webchat")
    assert "Sofia da GoDrive" in p and "Aceitam animais?" in p and "Promo inverno" in p
    assert feature_enabled(db, "webchat") and not feature_enabled(db, "whatsapp")
    db.close()


def test_agent_role_cannot_change_settings(client):
    db = SessionLocal()
    db.add(User(email="agente@godrive.test", name="Agente", role="agent", password_hash=hash_password("palavra-passe-agente")))
    db.commit()
    db.close()
    login(client, "agente@godrive.test", "palavra-passe-agente")
    assert client.get("/admin/settings").status_code == 403
    assert client.get("/admin/users").status_code == 403
    assert client.get("/admin/conversations").status_code == 200


def test_account_lockout(client):
    for _ in range(5):
        login(client, password="errada-errada-errada")
    r = login(client)  # palavra-passe certa mas conta bloqueada
    assert r.status_code == 200 and "bloqueada" in r.text


def test_human_reply_from_panel(client):
    wa.sender.sent.clear()
    db = SessionLocal()
    conv = Conversation(channel="whatsapp", external_id="351933333333")
    db.add(conv)
    db.commit()
    cid = conv.id
    db.close()
    login(client)
    page = client.get(f"/admin/conversations/{cid}")
    r = client.post(f"/admin/conversations/{cid}/reply", data={"text": "Olá, sou a Marta.", "csrf": csrf_of(page.text)})
    assert r.status_code == 200, r.text[:300]
    assert wa.sender.sent[-1]["text"]["body"] == "Olá, sou a Marta."
    db = SessionLocal()
    assert db.get(Conversation, cid).status == "human"
    db.close()
