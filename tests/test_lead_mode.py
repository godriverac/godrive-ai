"""Modo "pedidos de orçamento": WhatsApp a funcionar sem ligação ao Way2Rentals."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.channels import whatsapp as wa
from app.db import SessionLocal
from app.engine import llm as llmmod
from app.engine.llm import ScriptedLLM
from app.engine.prompts import build_system_prompt
from app.engine.tools import ToolContext, active_tools, execute_tool
from app.main import create_app
from app.models import Conversation, QuoteRequest
from app.rentals.factory import set_rentals
from app.rentals.off import NoRentalsClient
from tests.helpers import future, last_tool_result, text, tool
from tests.test_channels_admin import csrf_of, login, sign, wa_payload


@pytest.fixture(autouse=True)
def off_mode(fresh_state):
    set_rentals(NoRentalsClient())


def test_no_price_tools_in_lead_mode(db):
    names = {t["name"] for t in active_tools()}
    assert "register_quote_request" in names
    assert not names & {"search_offers", "prepare_reservation", "confirm_reservation"}
    conv = Conversation(channel="whatsapp", external_id="351900000009")
    db.add(conv)
    db.flush()
    res, err = execute_tool(ToolContext(db, conv, 1), "search_offers", {"pickup_station": "OPO"})
    assert err and "desconhecida" in res["error"]
    p = build_system_prompt(db, "whatsapp")
    assert "PEDIDOS DE ORÇAMENTO" in p and "Nunca dês preços" in p


def test_quote_request_validation(db):
    conv = Conversation(channel="whatsapp", external_id="351900000010")
    db.add(conv)
    db.flush()
    ctx = ToolContext(db, conv, 1)
    res, err = execute_tool(ctx, "register_quote_request", {"pickup_location": "Porto Aeroporto", "return_location": "Porto",
                                                            "pickup_datetime": "2020-01-01T10:00", "return_datetime": "2020-01-02T10:00"})
    assert err and "passou" in res["error"]


def test_whatsapp_quote_request_end_to_end():
    wa.sender.sent.clear()
    seen = {}

    def after(messages):
        seen["result"] = json.loads(last_tool_result(messages))
        return text("Obrigado, Maria! Registei o seu pedido. " + seen["result"]["tell_customer"])

    llmmod.set_llm(ScriptedLLM([
        tool("register_quote_request", {"pickup_location": "Porto Aeroporto", "return_location": "Porto Aeroporto",
                                        "pickup_datetime": future(30), "return_datetime": future(37), "passengers": 4,
                                        "needs": "cadeira de criança, automático", "customer_name": "Maria Costa",
                                        "language": "pt"}),
        after,
    ]))
    with TestClient(create_app()) as client:
        body = wa_payload("wamid.lead1", "Quero um carro no Porto de 8 a 15 de janeiro, 4 pessoas", "351912345678")
        client.post("/webhooks/whatsapp", content=body,
                    headers={"X-Hub-Signature-256": sign(body), "Content-Type": "application/json"})
        assert "Registei o seu pedido" in wa.sender.sent[-1]["text"]["body"]
        db = SessionLocal()
        qr = db.scalars(select(QuoteRequest)).one()
        assert qr.contact == "+351912345678" and qr.passengers == 4 and qr.customer_name == "Maria Costa"
        db.close()
        # painel: lista e mudança de estado
        login(client)
        page = client.get("/admin/quote-requests")
        assert page.status_code == 200 and "Maria Costa" in page.text
        client.post(f"/admin/quote-requests/{qr.id}/status", data={"status": "booked", "csrf": csrf_of(page.text)})
        dash = client.get("/admin/")
        assert "modo pedidos de orçamento" in dash.text and "100.0%" in dash.text


def test_ad_origin_and_colleague_reply_from_app():
    wa.sender.sent.clear()
    llmmod.set_llm(ScriptedLLM([text("Olá! Para que datas precisa?"), text("não devia responder")]))
    with TestClient(create_app()) as client:
        msg = {"id": "wamid.ad1", "from": "351913000000", "type": "text", "text": {"body": "Vi o anúncio"},
               "referral": {"source_type": "ad", "source_id": "120200", "headline": "Inverno no Porto"}}
        body = json.dumps({"entry": [{"changes": [{"value": {"messages": [msg]}}]}]}).encode()
        client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": sign(body), "Content-Type": "application/json"})
        echo = json.dumps({"entry": [{"changes": [{"field": "smb_message_echoes", "value": {"message_echoes": [
            {"from": "351220000000", "to": "351913000000", "id": "wamid.e1", "type": "text", "text": {"body": "Olá, é a Rita!"}}]}}]}]}).encode()
        client.post("/webhooks/whatsapp", content=echo, headers={"X-Hub-Signature-256": sign(echo), "Content-Type": "application/json"})
        body2 = wa_payload("wamid.ad2", "Obrigado Rita", "351913000000")
        client.post("/webhooks/whatsapp", content=body2, headers={"X-Hub-Signature-256": sign(body2), "Content-Type": "application/json"})
        assert [m["text"]["body"] for m in wa.sender.sent] == ["Olá! Para que datas precisa?"]
        db = SessionLocal()
        conv = db.scalars(select(Conversation).where(Conversation.external_id == "351913000000")).one()
        assert conv.status == "human" and conv.source.startswith("anúncio 120200")
        db.close()
        login(client)
        assert "Anúncio" in client.get("/admin/").text
