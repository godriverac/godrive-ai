"""Configuração central. Todas as credenciais vêm de variáveis de ambiente (.env) — nunca do código."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "sim", "on"}


@dataclass(frozen=True)
class Settings:
    # Ambiente: development | test | production
    environment: str = field(default_factory=lambda: _env("APP_ENV", "development"))
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./godrive_dev.db"))
    secret_key: str = field(default_factory=lambda: _env("SECRET_KEY", "dev-only-change-me"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "http://localhost:8000"))

    # Rentals: "mock" (simulação) ou "http" (integração real, aguarda documentação do fornecedor)
    rentals_mode: str = field(default_factory=lambda: _env("RENTALS_MODE", "mock"))
    # Way2Rentals (API v2.0). Credenciais SÓ no .env do servidor — nunca no código nem em documentos.
    w2r_base_url: str = field(default_factory=lambda: _env("W2R_BASE_URL", "https://api.way2rentals.com/v2.0"))
    w2r_username: str | None = field(default_factory=lambda: _env("W2R_USERNAME"))
    w2r_password: str | None = field(default_factory=lambda: _env("W2R_PASSWORD"))
    w2r_secret: str | None = field(default_factory=lambda: _env("W2R_SECRET"))
    w2r_rent_id: int = field(default_factory=lambda: int(_env("W2R_RENT_ID", "0")))
    w2r_agency_id: int | None = field(default_factory=lambda: int(_env("W2R_AGENCY_ID")) if _env("W2R_AGENCY_ID") else None)
    w2r_pay_on_arrival: bool = field(default_factory=lambda: _bool("W2R_PAY_ON_ARRIVAL", True))
    # Confirmado pelo suporte (11/12/2026): só formulário; JSON no corpo não é suportado.
    w2r_body_format: str = field(default_factory=lambda: _env("W2R_BODY_FORMAT", "form"))
    # Origem da reserva (campo "source" = id de booking/getDocumentSources). Atuais: 2 Telefone (Direto),
    # 5 WhatsApp, 6 Online - Site. Podem ser criadas origens "GoDrive AI — ..." no Rentals e usar os novos ids.
    w2r_source_whatsapp: int = field(default_factory=lambda: int(_env("W2R_SOURCE_WHATSAPP", "5")))
    w2r_source_voice: int = field(default_factory=lambda: int(_env("W2R_SOURCE_VOICE", "2")))
    w2r_source_webchat: int = field(default_factory=lambda: int(_env("W2R_SOURCE_WEBCHAT", "6")))
    # Para booking/addPayment (fase futura): ids de booking/getPaymentTypes e booking/getPaymentModes.
    w2r_payment_type: int | None = field(default_factory=lambda: int(_env("W2R_PAYMENT_TYPE")) if _env("W2R_PAYMENT_TYPE") else None)
    w2r_payment_mode: int | None = field(default_factory=lambda: int(_env("W2R_PAYMENT_MODE")) if _env("W2R_PAYMENT_MODE") else None)
    # O Way2Rentals não tem ambiente de testes: enquanto isto estiver desligado, com o Rentals real só
    # se podem criar reservas para os emails de teste autorizados abaixo.
    rentals_allow_real_bookings: bool = field(default_factory=lambda: _bool("RENTALS_ALLOW_REAL_BOOKINGS", False))
    rentals_test_customer_emails: tuple = field(default_factory=lambda: tuple(
        e.strip().lower() for e in (_env("RENTALS_TEST_CUSTOMER_EMAILS", "") or "").split(",") if e.strip()))

    # Inteligência artificial
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "anthropic"))
    anthropic_api_key: str | None = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "claude-sonnet-5-5"))
    llm_model_voice: str = field(default_factory=lambda: _env("LLM_MODEL_VOICE", "claude-haiku-4-5"))
    # Preço por milhão de tokens (USD) para o cálculo de custos no painel — ajustar à tabela em vigor
    llm_price_input_per_mtok: float = field(default_factory=lambda: float(_env("LLM_PRICE_INPUT_PER_MTOK", "2.0")))
    llm_price_output_per_mtok: float = field(default_factory=lambda: float(_env("LLM_PRICE_OUTPUT_PER_MTOK", "10.0")))

    # WhatsApp Business Cloud API (Meta)
    whatsapp_verify_token: str | None = field(default_factory=lambda: _env("WHATSAPP_VERIFY_TOKEN"))
    whatsapp_app_secret: str | None = field(default_factory=lambda: _env("WHATSAPP_APP_SECRET"))
    whatsapp_access_token: str | None = field(default_factory=lambda: _env("WHATSAPP_ACCESS_TOKEN"))
    whatsapp_phone_number_id: str | None = field(default_factory=lambda: _env("WHATSAPP_PHONE_NUMBER_ID"))
    whatsapp_graph_version: str = field(default_factory=lambda: _env("WHATSAPP_GRAPH_VERSION", "v23.0"))

    # Email de confirmação (qualquer fornecedor SMTP: Google Workspace, Microsoft 365, Brevo...)
    smtp_host: str | None = field(default_factory=lambda: _env("SMTP_HOST"))
    smtp_port: int = field(default_factory=lambda: int(_env("SMTP_PORT", "587")))
    smtp_username: str | None = field(default_factory=lambda: _env("SMTP_USERNAME"))
    smtp_password: str | None = field(default_factory=lambda: _env("SMTP_PASSWORD"))
    email_from: str | None = field(default_factory=lambda: _env("EMAIL_FROM"))  # ex.: GoDrive <reservas@godrive.pt>
    email_bcc: str | None = field(default_factory=lambda: _env("EMAIL_BCC"))    # cópia interna (opcional)

    # Voz (plataforma de voz chama o nosso motor como "custom LLM")
    voice_shared_secret: str | None = field(default_factory=lambda: _env("VOICE_SHARED_SECRET"))

    # Regras de negócio
    quote_ttl_minutes: int = field(default_factory=lambda: int(_env("QUOTE_TTL_MINUTES", "30")))
    retention_days: int = field(default_factory=lambda: int(_env("RETENTION_DAYS", "365")))
    webchat_rate_limit_per_minute: int = field(default_factory=lambda: int(_env("WEBCHAT_RATE_LIMIT", "20")))

    # Primeiro administrador (só usado se não existir nenhum utilizador)
    bootstrap_admin_email: str | None = field(default_factory=lambda: _env("BOOTSTRAP_ADMIN_EMAIL"))
    bootstrap_admin_password: str | None = field(default_factory=lambda: _env("BOOTSTRAP_ADMIN_PASSWORD"))

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_production(self) -> list[str]:
        """Devolve a lista de problemas que impedem o arranque em produção."""
        problems = []
        if self.secret_key in ("", "dev-only-change-me") or len(self.secret_key) < 32:
            problems.append("SECRET_KEY tem de ter pelo menos 32 caracteres aleatórios.")
        if self.database_url.startswith("sqlite"):
            problems.append("Em produção, DATABASE_URL tem de apontar para PostgreSQL.")
        if self.rentals_mode == "mock":  # "off" (pedidos de orçamento) é permitido
            problems.append("Em produção, RENTALS_MODE não pode ser 'mock'.")
        if not self.anthropic_api_key:
            problems.append("ANTHROPIC_API_KEY em falta.")
        if not self.public_base_url.startswith("https://"):
            problems.append("PUBLIC_BASE_URL tem de usar https.")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()
