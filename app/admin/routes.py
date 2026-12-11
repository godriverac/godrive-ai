"""Painel de gestão privado da GoDrive."""
from __future__ import annotations

import secrets
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import log_event
from app.db import get_db
from app.metrics import dashboard, service_status
from app.models import Conversation, EventLog, Handover, Message, Payment, QuoteRequest, Reservation, User, utcnow
from app.rentals.factory import get_rentals
from app.security import hash_password, verify_password
from app.settings_store import DEFAULTS, get_setting, set_setting

router = APIRouter(prefix="/admin", include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
ROLES = {"agent": 1, "manager": 2, "admin": 3}
ROLE_LABEL = {"agent": "Colaborador", "manager": "Gestor", "admin": "Administrador"}
CHANNEL_LABEL = {"voice": "Telefone", "whatsapp": "WhatsApp", "webchat": "Chat do site"}
OUTCOME_LABEL = {"booked": "Reserva", "quote_only": "Orçamento", "info": "Informação", "lost": "Perdido",
                 "handover": "Humano", None: "—"}
templates.env.globals.update(CHANNEL_LABEL=CHANNEL_LABEL, OUTCOME_LABEL=OUTCOME_LABEL, ROLE_LABEL=ROLE_LABEL)
LOCK_AFTER = 5


class NotLoggedIn(Exception):
    pass


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if user is None or not user.active:
        raise NotLoggedIn()
    return user


def require(role: str):
    def dep(user: User = Depends(current_user)) -> User:
        if ROLES[user.role] < ROLES[role]:
            raise HTTPException(403, "Sem permissão.")
        return user
    return dep


def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = request.session["csrf"] = secrets.token_urlsafe(24)
    return tok


def check_csrf(request: Request, token: str) -> None:
    if not token or not secrets.compare_digest(token, request.session.get("csrf", "")):
        raise HTTPException(400, "Pedido inválido (CSRF). Recarregue a página.")


def render(request: Request, name: str, user: User | None = None, **ctx):
    return templates.TemplateResponse(request, name, {"user": user, "csrf": csrf_token(request), **ctx})


# ---------------- Autenticação ----------------
@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return render(request, "login.html", error=None)


@router.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), csrf: str = Form(""),
          db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    user = db.scalars(select(User).where(User.email == email.strip().lower())).first()
    now = utcnow()
    if user and user.locked_until and user.locked_until > now:
        return render(request, "login.html", error="Conta bloqueada temporariamente. Tente dentro de 15 minutos.")
    if not user or not user.active or not verify_password(password, user.password_hash):
        if user:
            user.failed_logins += 1
            if user.failed_logins >= LOCK_AFTER:
                user.locked_until = now + timedelta(minutes=15)
                user.failed_logins = 0
        log_event(db, "security", email[:200], "login_failed")
        db.commit()
        return render(request, "login.html", error="Email ou palavra-passe incorretos.")
    user.failed_logins = 0
    request.session.clear()
    request.session["uid"] = user.id
    log_event(db, "audit", user.email, "login")
    db.commit()
    return RedirectResponse("/admin/", 303)


@router.post("/logout")
def logout(request: Request, csrf: str = Form("")):
    check_csrf(request, csrf)
    request.session.clear()
    return RedirectResponse("/admin/login", 303)


# ---------------- Painel ----------------
@router.get("/", response_class=HTMLResponse)
def home(request: Request, days: int = 30, user: User = Depends(current_user), db: Session = Depends(get_db)):
    days = max(1, min(days, 365))
    return render(request, "dashboard.html", user, m=dashboard(db, days), status=service_status(db))


@router.get("/conversations", response_class=HTMLResponse)
def conversations(request: Request, channel: str = "", outcome: str = "", user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    q = select(Conversation).order_by(Conversation.created_at.desc()).limit(300)
    if channel:
        q = q.where(Conversation.channel == channel)
    if outcome:
        q = q.where(Conversation.outcome == outcome)
    return render(request, "conversations.html", user, rows=db.scalars(q).all(), channel=channel, outcome=outcome)


@router.get("/conversations/{cid}", response_class=HTMLResponse)
def conversation_detail(cid: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    conv = db.get(Conversation, cid)
    if conv is None:
        raise HTTPException(404)
    msgs = db.scalars(select(Message).where(Message.conversation_id == cid).order_by(Message.id)).all()
    res = db.scalars(select(Reservation).where(Reservation.conversation_id == cid)).all()
    hos = db.scalars(select(Handover).where(Handover.conversation_id == cid)).all()
    return render(request, "conversation.html", user, conv=conv, msgs=msgs, reservations=res, handovers=hos)


@router.post("/conversations/{cid}/reply")
def conversation_reply(cid: str, request: Request, text: str = Form(...), csrf: str = Form(""),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    conv = db.get(Conversation, cid)
    if conv is None:
        raise HTTPException(404)
    text = text.strip()[:4000]
    if text:
        if conv.channel == "whatsapp":
            from app.channels.whatsapp import sender
            sender.send_text(conv.external_id, text)
        db.add(Message(conversation_id=cid, role="human_agent", content=text, turn=conv.turn_count))
        conv.status = "human"
        log_event(db, "audit", user.email, "human_reply", {"conversation": cid})
        db.commit()
    return RedirectResponse(f"/admin/conversations/{cid}", 303)


@router.post("/conversations/{cid}/status")
def conversation_status(cid: str, request: Request, status: str = Form(...), csrf: str = Form(""),
                        user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    conv = db.get(Conversation, cid)
    if conv is None or status not in ("ai", "human", "closed"):
        raise HTTPException(400)
    conv.status = status
    log_event(db, "audit", user.email, f"conversation_status:{status}", {"conversation": cid})
    db.commit()
    return RedirectResponse(f"/admin/conversations/{cid}", 303)


@router.get("/handovers", response_class=HTMLResponse)
def handovers(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Handover).order_by(Handover.status.desc(), Handover.created_at.desc()).limit(300)).all()
    return render(request, "handovers.html", user, rows=rows)


@router.post("/handovers/{hid}/resolve")
def resolve_handover(hid: int, request: Request, csrf: str = Form(""), user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    h = db.get(Handover, hid)
    if h is None:
        raise HTTPException(404)
    h.status, h.resolved_by, h.resolved_at = "resolved", user.email, utcnow()
    log_event(db, "audit", user.email, "handover_resolved", {"handover": hid})
    db.commit()
    return RedirectResponse("/admin/handovers", 303)


QR_STATUS = {"open": "Por responder", "answered": "Proposta enviada", "booked": "Reservou", "lost": "Não avançou"}
templates.env.globals.update(QR_STATUS=QR_STATUS)


@router.get("/quote-requests", response_class=HTMLResponse)
def quote_requests(request: Request, status: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(QuoteRequest).order_by(QuoteRequest.created_at.desc()).limit(500)
    if status:
        q = q.where(QuoteRequest.status == status)
    return render(request, "quote_requests.html", user, rows=db.scalars(q).all(), status=status)


@router.post("/quote-requests/{qid}/status")
def quote_request_status(qid: int, request: Request, status: str = Form(...), csrf: str = Form(""),
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    qr = db.get(QuoteRequest, qid)
    if qr is None or status not in QR_STATUS:
        raise HTTPException(400)
    qr.status, qr.handled_by, qr.handled_at = status, user.email, utcnow()
    conv = db.get(Conversation, qr.conversation_id)
    if conv is not None and status in ("booked", "lost"):
        conv.outcome = status
    log_event(db, "audit", user.email, f"quote_request:{status}", {"quote_request": qid})
    db.commit()
    return RedirectResponse("/admin/quote-requests", 303)


PAY_STATUS = {"awaiting_link": "Falta enviar o link", "link_sent": "Link enviado", "overdue": "Prazo expirado",
              "paid": "Pago", "cancelled": "Anulada"}
templates.env.globals.update(PAY_STATUS=PAY_STATUS)


@router.get("/payments", response_class=HTMLResponse)
def payments_page(request: Request, msg: str = "", user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.payments import flag_overdue
    flag_overdue(db)
    rows = db.execute(select(Payment, Reservation).join(Reservation, Payment.reservation_id == Reservation.id)
                      .order_by(Payment.deadline)).all()
    return render(request, "payments.html", user, rows=rows, msg=msg)


@router.post("/payments/{pid}/{action}")
def payments_action(pid: int, action: str, request: Request, value: str = Form(""), csrf: str = Form(""),
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    from app.payments import PaymentError, cancel_unpaid, mark_paid, send_link
    from app.rentals.base import RentalsError
    check_csrf(request, csrf)
    p = db.get(Payment, pid)
    if p is None or action not in ("link", "paid", "cancel"):
        raise HTTPException(400)
    msg = "Feito."
    try:
        if action == "link":
            msg = "Link enviado ao cliente." if send_link(db, p, value, user.email) else \
                "Link guardado — este canal não permite envio automático: envie-o ao cliente por email/SMS."
        elif action == "paid":
            mark_paid(db, p, value, user.email)
            msg = "Pagamento registado e cliente avisado."
        else:
            if ROLES[user.role] < ROLES["manager"]:
                raise HTTPException(403, "Só gestores podem anular reservas.")
            cancel_unpaid(db, p, user.email)
            msg = "Reserva anulada no Way2Rentals."
    except (PaymentError, RentalsError) as exc:
        db.rollback()
        msg = str(exc)
    from urllib.parse import quote
    return RedirectResponse(f"/admin/payments?msg={quote(msg)}", 303)


@router.post("/reservations/{rid}/email")
def resend_email(rid: int, request: Request, csrf: str = Form(""), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    from app.emailer import send_confirmation
    check_csrf(request, csrf)
    res = db.get(Reservation, rid)
    if res is None:
        raise HTTPException(404)
    send_confirmation(db, res, actor=user.email)
    db.commit()
    return RedirectResponse("/admin/reservations", 303)


@router.get("/reservations", response_class=HTMLResponse)
def reservations(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Reservation).order_by(Reservation.created_at.desc()).limit(500)).all()
    return render(request, "reservations.html", user, rows=rows)


@router.get("/events", response_class=HTMLResponse)
def events(request: Request, kind: str = "", user: User = Depends(require("manager")), db: Session = Depends(get_db)):
    q = select(EventLog).order_by(EventLog.id.desc()).limit(500)
    if kind:
        q = q.where(EventLog.kind == kind)
    return render(request, "events.html", user, rows=db.scalars(q).all(), kind=kind)


# ---------------- Configuração (sem programação) ----------------
@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request, saved: int = 0, user: User = Depends(require("manager")),
                  db: Session = Depends(get_db)):
    values = {k: get_setting(db, k) for k in DEFAULTS}
    try:
        stations = get_rentals().list_stations()
    except Exception:
        stations = []
    return render(request, "settings.html", user, v=values, stations=stations, saved=saved)


@router.post("/settings")
async def settings_save(request: Request, user: User = Depends(require("manager")), db: Session = Depends(get_db)):
    form = await request.form()
    check_csrf(request, form.get("csrf", ""))
    for key in ("assistant_name", "extra_instructions", "commercial_notes", "business_hours", "human_transfer_phone",
                "stations_info", "quote_response_time", "booking_url", "confirmation_email_notes"):
        new = str(form.get(key, "")).strip()[:8000]
        if new != get_setting(db, key):
            set_setting(db, key, new, user.email)
    faq = []
    for q, a in zip(form.getlist("faq_q"), form.getlist("faq_a")):
        if str(q).strip() and str(a).strip():
            faq.append({"q": str(q).strip()[:500], "a": str(a).strip()[:2000]})
    if faq != get_setting(db, "faq"):
        set_setting(db, "faq", faq, user.email)
    notes = {k.removeprefix("station_"): str(v).strip()[:1000] for k, v in form.items() if k.startswith("station_")}
    if notes != get_setting(db, "station_notes"):
        set_setting(db, "station_notes", notes, user.email)
    features = {name: form.get(f"feat_{name}") == "on" for name in DEFAULTS["features"]}
    if features != get_setting(db, "features"):
        set_setting(db, "features", features, user.email)
    return RedirectResponse("/admin/settings?saved=1", 303)


# ---------------- Utilizadores ----------------
@router.get("/users", response_class=HTMLResponse)
def users(request: Request, error: str = "", user: User = Depends(require("admin")), db: Session = Depends(get_db)):
    return render(request, "users.html", user, rows=db.scalars(select(User).order_by(User.email)).all(), error=error)


@router.post("/users")
def create_user(request: Request, email: str = Form(...), name: str = Form(...), role: str = Form(...),
                password: str = Form(...), csrf: str = Form(""), user: User = Depends(require("admin")),
                db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    email = email.strip().lower()
    if role not in ROLES:
        raise HTTPException(400)
    if db.scalars(select(User).where(User.email == email)).first():
        return RedirectResponse("/admin/users?error=Esse+email+já+existe", 303)
    try:
        pw = hash_password(password)
    except ValueError as exc:
        return RedirectResponse(f"/admin/users?error={exc}", 303)
    db.add(User(email=email, name=name.strip()[:200], role=role, password_hash=pw))
    log_event(db, "audit", user.email, "user_created", {"email": email, "role": role})
    db.commit()
    return RedirectResponse("/admin/users", 303)


@router.post("/users/{uid}/toggle")
def toggle_user(uid: int, request: Request, csrf: str = Form(""), user: User = Depends(require("admin")),
                db: Session = Depends(get_db)):
    check_csrf(request, csrf)
    target = db.get(User, uid)
    if target is None or target.id == user.id:
        raise HTTPException(400, "Não pode desativar a sua própria conta.")
    target.active = not target.active
    log_event(db, "audit", user.email, "user_toggled", {"email": target.email, "active": target.active})
    db.commit()
    return RedirectResponse("/admin/users", 303)


@router.get("/test-chat", response_class=HTMLResponse)
def test_chat(request: Request, user: User = Depends(current_user)):
    return render(request, "test_chat.html", user)
