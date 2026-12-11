import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-secret-key-test-secret-key-0123456789")
os.environ.setdefault("WHATSAPP_APP_SECRET", "wa-secret")
os.environ.setdefault("WHATSAPP_VERIFY_TOKEN", "verify-me")
os.environ.setdefault("VOICE_SHARED_SECRET", "voice-secret")
os.environ.setdefault("BOOTSTRAP_ADMIN_EMAIL", "admin@godrive.test")
os.environ.setdefault("BOOTSTRAP_ADMIN_PASSWORD", "uma-palavra-passe-forte")

import pytest  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.engine import llm as llmmod  # noqa: E402
from app.rentals.factory import set_rentals  # noqa: E402
from app.rentals.mock import MockRentalsClient  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_state(tmp_path):
    dbmod.init_engine(f"sqlite:///{tmp_path}/test.db")
    rentals = MockRentalsClient()
    set_rentals(rentals)
    llmmod.set_llm(None)
    yield rentals
    llmmod.set_llm(None)


@pytest.fixture
def rentals(fresh_state):
    return fresh_state


@pytest.fixture
def db():
    s = dbmod.SessionLocal()
    yield s
    s.close()
