"""Motor de conversa: o mesmo para telefone, WhatsApp e chat do site."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import log_event
from app.config import get_settings
from app.engine.llm import LLMNotConfigured, get_llm
from app.engine.prompts import build_system_prompt
from app.engine.tools import ToolContext, active_tools, execute_tool
from app.models import Conversation, Message
from app.security import sanitize_inbound

logger = logging.getLogger("godrive.agent")
MAX_TOOL_ROUNDS = 8
HISTORY_LIMIT = 60

FALLBACK = {
    "pt": "Peço desculpa, estou com uma dificuldade técnica. Vou pedir a um colega que continue o seu atendimento.",
    "en": "I'm sorry, I'm having a technical issue. I'll ask a colleague to continue helping you.",
}
CARD_WARNING = {
    "pt": "Por segurança, não partilhe dados de cartão bancário por aqui — removi-os. O pagamento é feito por meios seguros.",
    "en": "For your security, please don't share card details here — I've removed them. Payment is handled securely.",
}


@dataclass
class AgentReply:
    text: str | None
    actions: list[dict] = field(default_factory=list)
    handed_over: bool = False


def get_or_create_conversation(db: Session, channel: str, external_id: str) -> Conversation:
    conv = db.scalars(
        select(Conversation)
        .where(Conversation.channel == channel, Conversation.external_id == external_id,
               Conversation.status != "closed")
        .order_by(Conversation.created_at.desc())
    ).first()
    if conv is None:
        conv = Conversation(channel=channel, external_id=external_id)
        db.add(conv)
        db.flush()
    return conv


def _history(db: Session, conv: Conversation) -> list[dict]:
    rows = db.scalars(
        select(Message).where(Message.conversation_id == conv.id, Message.role.in_(("user", "assistant")))
        .order_by(Message.id.desc()).limit(HISTORY_LIMIT)
    ).all()[::-1]
    msgs = [{"role": r.role, "content": r.data["content"] if r.data else r.content} for r in rows]
    # O histórico tem de começar numa mensagem de texto do cliente (não num resultado de ferramenta)
    while msgs and not (msgs[0]["role"] == "user" and isinstance(msgs[0]["content"], str)):
        msgs.pop(0)
    return _normalize(msgs)


def _blocks(content) -> list[dict]:
    return [{"type": "text", "text": content}] if isinstance(content, str) else list(content)


def _normalize(msgs: list[dict]) -> list[dict]:
    """Repara históricos interrompidos por erros: junta mensagens seguidas do mesmo papel e
    remove pedidos de ferramenta sem resultado correspondente."""
    out: list[dict] = []
    for i, m in enumerate(msgs):
        if m["role"] == "assistant":
            tool_ids = {b["id"] for b in _blocks(m["content"]) if b.get("type") == "tool_use"}
            if tool_ids:
                nxt = msgs[i + 1] if i + 1 < len(msgs) else None
                answered = {b.get("tool_use_id") for b in _blocks(nxt["content"])} if nxt and nxt["role"] == "user" else set()
                if not tool_ids <= answered:
                    continue
        if m["role"] == "user" and out and out[-1]["role"] == "user":
            prev_ok = _blocks(out[-1]["content"])  # já validado ao ser adicionado
            # resultados de ferramentas órfãos (cujo pedido foi removido) são descartados
            cur_ok = [b for b in _blocks(m["content"]) if b.get("type") != "tool_result"]
            if cur_ok:
                out[-1] = {"role": "user", "content": prev_ok + cur_ok}
            continue
        if m["role"] == "user" and any(b.get("type") == "tool_result" for b in _blocks(m["content"])):
            if not out or out[-1]["role"] != "assistant":
                continue
        if out and out[-1]["role"] == m["role"] == "assistant":
            out[-1] = {"role": "assistant", "content": _blocks(out[-1]["content"]) + _blocks(m["content"])}
            continue
        out.append(m)
    return out


def _store(db: Session, conv: Conversation, role: str, content, turn: int, text: str | None = None):
    if isinstance(content, str):
        db.add(Message(conversation_id=conv.id, role=role, content=content, turn=turn))
    else:
        db.add(Message(conversation_id=conv.id, role=role, content=text or "", data={"content": content}, turn=turn))


def _lang(conv: Conversation) -> str:
    return "pt" if (conv.language or "pt").startswith("pt") else "en"


def handle_message(db: Session, conv: Conversation, user_text: str) -> AgentReply:
    settings = get_settings()
    text, had_card = sanitize_inbound(user_text)
    if had_card:
        log_event(db, "security", "system", "card_data_redacted", {"conversation": conv.id})
    conv.turn_count += 1
    turn = conv.turn_count
    _store(db, conv, "user", text or "(mensagem vazia)", turn)
    db.commit()

    if conv.status == "human":
        db.commit()
        return AgentReply(None, handed_over=True)  # um colaborador está a tratar

    ctx = ToolContext(db=db, conversation=conv, turn=turn)
    try:
        llm = get_llm()
    except LLMNotConfigured as exc:
        log_event(db, "integration_error", "llm", "not_configured", {"error": str(exc)})
        db.commit()
        return AgentReply(FALLBACK[_lang(conv)])

    system = build_system_prompt(db, conv.channel)
    model = settings.llm_model_voice if conv.channel == "voice" else settings.llm_model
    messages = _history(db, conv)
    final_text = ""
    try:
        for _ in range(MAX_TOOL_ROUNDS):
            resp = llm.complete(system, messages, active_tools(), model=model)
            conv.ai_input_tokens += resp.input_tokens
            conv.ai_output_tokens += resp.output_tokens
            conv.ai_cost_usd += (resp.input_tokens * settings.llm_price_input_per_mtok
                                 + resp.output_tokens * settings.llm_price_output_per_mtok) / 1_000_000
            messages.append({"role": "assistant", "content": resp.content})
            _store(db, conv, "assistant", resp.content, turn, text=resp.text)
            if not resp.tool_uses:
                final_text = resp.text
                break
            results = []
            for tu in resp.tool_uses:
                result, is_error = execute_tool(ctx, tu["name"], tu.get("input"))
                results.append({"type": "tool_result", "tool_use_id": tu["id"],
                                "content": json.dumps(result, ensure_ascii=False, default=str),
                                "is_error": is_error})
            messages.append({"role": "user", "content": results})
            _store(db, conv, "user", results, turn, text="[resultados de ferramentas]")
            db.commit()  # grava já o efeito das ferramentas (ex.: reserva criada no Rentals)
        else:
            raise RuntimeError("Demasiadas chamadas de ferramentas seguidas.")
    except Exception as exc:  # erro do LLM ou inesperado: nunca deixar o cliente sem resposta
        logger.exception("Erro no agente")
        db.rollback()
        log_event(db, "integration_error", "llm", "agent_failure", {"error": str(exc)[:500], "conversation": conv.id})
        db.commit()
        return AgentReply(FALLBACK[_lang(conv)])

    if had_card:
        final_text = CARD_WARNING[_lang(conv)] + "\n\n" + final_text
    db.commit()
    return AgentReply(final_text or None, ctx.actions, handed_over=conv.status == "human")
