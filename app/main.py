"""Ponto de entrada do GoDrive AI."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import select
from starlette.middleware.sessions import SessionMiddleware

from app.admin.routes import NotLoggedIn
from app.admin.routes import router as admin_router
from app.channels.voice import router as voice_router
from app.channels.webchat import router as webchat_router
from app.channels.whatsapp import router as whatsapp_router
from app.config import get_settings
from app.db import SessionLocal, get_engine
from app.models import User
from app.security import hash_password

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def bootstrap_admin() -> None:
    s = get_settings()
    db = SessionLocal()
    try:
        if db.scalars(select(User)).first() is None and s.bootstrap_admin_email and s.bootstrap_admin_password:
            db.add(User(email=s.bootstrap_admin_email.lower(), name="Administrador", role="admin",
                        password_hash=hash_password(s.bootstrap_admin_password)))
            db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.is_production:
        problems = s.validate_for_production()
        if problems:
            raise RuntimeError("Configuração de produção inválida:\n- " + "\n- ".join(problems))
    get_engine()  # cria as tabelas se ainda não existirem
    bootstrap_admin()
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="GoDrive AI", lifespan=lifespan,
                  docs_url=None if s.is_production else "/docs", redoc_url=None)
    app.add_middleware(SessionMiddleware, secret_key=s.secret_key, session_cookie="godrive_admin",
                       max_age=8 * 3600, same_site="strict", https_only=s.is_production)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if s.is_production:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return response

    @app.exception_handler(NotLoggedIn)
    async def _login_redirect(request: Request, exc: NotLoggedIn):
        return RedirectResponse("/admin/login", 303)

    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(admin_router)
    app.include_router(webchat_router)
    app.include_router(whatsapp_router)
    app.include_router(voice_router)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/")
    def root():
        return RedirectResponse("/admin/")

    return app


app = create_app()
