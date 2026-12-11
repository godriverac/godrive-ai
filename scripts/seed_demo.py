"""Cria dados de DEMONSTRAÇÃO (fictícios) para ver o painel a funcionar sem chaves de API.
Uso: python scripts/seed_demo.py   (só em desenvolvimento — recusa correr em produção)"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, init_engine  # noqa: E402
from app.engine import llm as llmmod  # noqa: E402
from app.engine.agent import get_or_create_conversation, handle_message  # noqa: E402
from app.engine.llm import LLMResponse, ScriptedLLM  # noqa: E402
from app.main import bootstrap_admin  # noqa: E402
from tests.helpers import future, last_tool_result, text, tool  # noqa: E402

if get_settings().is_production:
    sys.exit("Recusado: não correr dados de demonstração em produção.")

init_engine()
bootstrap_admin()
db = SessionLocal()


def booking(channel, ext, station, cat, lang, first, last, email, days_ahead):
    st = {}

    def pick(m):
        st["q"] = next(o for o in json.loads(last_tool_result(m))["offers"] if o["category"] == cat)
        return text(f"Proposta: {st['q']['name']} por {st['q']['total_price']} EUR.")

    def prep(m):
        return tool("prepare_reservation", {"quote_id": st["q"]["quote_id"], "first_name": first, "last_name": last,
                                            "email": email, "phone": "+351910000000"})

    def ask(m):
        st["pb"] = json.loads(last_tool_result(m))["pending_booking_id"]
        return text("Confirma a reserva?")

    llmmod.set_llm(ScriptedLLM([
        tool("record_outcome", {"language": lang}),
        tool("search_offers", {"pickup_station": station, "return_station": station,
                               "pickup_datetime": future(days_ahead), "return_datetime": future(days_ahead + 4)}),
        pick, prep, ask,
        lambda m: tool("confirm_reservation", {"pending_booking_id": st["pb"]}),
        lambda m: tool("record_outcome", {"outcome": "booked", "summary": f"Reserva {cat} em {station}."}),
        text("Reserva confirmada."),
    ]))
    conv = get_or_create_conversation(db, channel, ext)
    for msg in ("Olá, preciso de um carro", "Os meus dados são...", "Sim, confirmo"):
        handle_message(db, conv, msg)
    if channel == "voice":
        conv.duration_seconds = 180
        db.commit()


def lost(channel, ext, lang, reason):
    llmmod.set_llm(ScriptedLLM([
        tool("search_offers", {"pickup_station": "LIS", "return_station": "FAO",
                               "pickup_datetime": future(30), "return_datetime": future(37)}),
        tool("record_outcome", {"language": lang, "outcome": "lost", "lost_reason": reason,
                                "summary": "Cliente pediu orçamento e não avançou."}),
        text("Obrigado pelo contacto!"),
    ]))
    conv = get_or_create_conversation(db, channel, ext)
    handle_message(db, conv, "How much for a week Lisbon to Faro?")
    if channel == "voice":
        conv.duration_seconds = 95
        db.commit()


booking("whatsapp", "351910000001", "LIS", "C", "pt", "Ana", "Silva", "ana.demo@example.com", 15)
booking("voice", "call-demo-1", "FAO", "F", "en", "John", "Smith", "john.demo@example.com", 40)
booking("webchat", "webdemo0000000000001", "OPO", "B", "fr", "Marie", "Dubois", "marie.demo@example.com", 25)
lost("voice", "call-demo-2", "de", "preço")
lost("whatsapp", "351910000002", "en", "a comparar com outras empresas")
llmmod.set_llm(ScriptedLLM([tool("request_human", {"reason": "Cliente reporta avaria na A2", "urgency": "high"}),
                            text("Vou passar a um colega.")]))
handle_message(db, get_or_create_conversation(db, "whatsapp", "351910000003"), "O carro avariou na A2!")
print("Dados de demonstração criados.")
