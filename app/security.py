"""Segurança: palavras-passe, assinaturas de webhooks, limitação de pedidos e proteção de dados."""
from __future__ import annotations

import hashlib
import hmac
import re
import threading
import time
from collections import defaultdict, deque

import bcrypt


# ---------- Palavras-passe ----------
def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("A palavra-passe tem de ter pelo menos 12 caracteres.")
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode(), hashed.encode())
    except ValueError:
        return False


# ---------- Assinatura do WhatsApp (X-Hub-Signature-256) ----------
def verify_meta_signature(app_secret: str, body: bytes, header_value: str | None) -> bool:
    if not app_secret or not header_value or not header_value.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header_value.removeprefix("sha256="))


def constant_time_equals(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return hmac.compare_digest(a.encode(), b.encode())


# ---------- Limitação de pedidos (memória; em produção multi-instância usar Redis) ----------
class RateLimiter:
    def __init__(self, limit: int, window_seconds: int = 60):
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


# ---------- Dados de cartões: nunca guardar nem enviar à IA ----------
_CARD_CANDIDATE = re.compile(r"(?:\d[ -]?){13,19}")


def _luhn_ok(digits: str) -> bool:
    total, parity = 0, len(digits) % 2
    for i, ch in enumerate(digits):
        d = int(ch)
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def redact_card_numbers(text: str) -> tuple[str, bool]:
    """Substitui números que parecem cartões bancários. Devolve (texto, encontrou_cartão)."""
    found = False

    def repl(m: re.Match) -> str:
        nonlocal found
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            found = True
            return "[DADOS DE CARTÃO REMOVIDOS]"
        return m.group(0)

    return _CARD_CANDIDATE.sub(repl, text), found


MAX_INBOUND_CHARS = 4000


def sanitize_inbound(text: str) -> tuple[str, bool]:
    text = (text or "").replace("\x00", "").strip()[:MAX_INBOUND_CHARS]
    return redact_card_numbers(text)
