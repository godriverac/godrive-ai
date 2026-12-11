from datetime import timedelta

import pytest

from app.config import Settings
from app.engine import llm as llmmod
from app.engine.agent import get_or_create_conversation, handle_message
from app.engine.llm import ScriptedLLM
from app.maintenance import purge
from app.metrics import dashboard
from app.models import Conversation, utcnow
from app.security import hash_password, redact_card_numbers, verify_meta_signature, verify_password
from tests.helpers import text


def test_card_redaction_only_luhn_valid():
    out, found = redact_card_numbers("cartão 4111-1111-1111-1111 e telefone 912345678 e ref 1234567890123")
    assert found and "4111" not in out and "912345678" in out and "1234567890123" in out


def test_password_hashing_and_minimum():
    h = hash_password("muito-segura-123")
    assert verify_password("muito-segura-123", h) and not verify_password("outra", h)
    with pytest.raises(ValueError):
        hash_password("curta")


def test_meta_signature():
    import hashlib
    import hmac
    sig = "sha256=" + hmac.new(b"s", b"body", hashlib.sha256).hexdigest()
    assert verify_meta_signature("s", b"body", sig)
    assert not verify_meta_signature("s", b"body2", sig)
    assert not verify_meta_signature("", b"body", sig)


def test_production_config_guard():
    s = Settings(environment="production", secret_key="x", database_url="sqlite:///a.db", rentals_mode="mock",
                 anthropic_api_key=None, public_base_url="http://x")
    assert len(s.validate_for_production()) == 5


def test_metrics_and_retention(db):
    llmmod.set_llm(ScriptedLLM([text("Olá")]))
    conv = get_or_create_conversation(db, "webchat", "m" * 20)
    handle_message(db, conv, "Olá")
    m = dashboard(db, 30)
    assert m["webchat_conversations"] == 1 and m["ai_cost_usd"] >= 0
    old = Conversation(channel="webchat", external_id="old" * 6)
    db.add(old)
    db.commit()
    old.updated_at = utcnow() - timedelta(days=400)
    db.commit()
    res = purge(365)
    assert res["conversations_deleted"] == 1
