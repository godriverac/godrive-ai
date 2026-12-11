"""Camada do modelo de linguagem. Troca de fornecedor sem mexer no resto da aplicação."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Protocol

from app.config import get_settings


@dataclass
class LLMResponse:
    content: list[dict]  # blocos: {"type":"text","text":...} | {"type":"tool_use","id","name","input"}
    stop_reason: str
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def text(self) -> str:
        return "".join(b.get("text", "") for b in self.content if b.get("type") == "text").strip()

    @property
    def tool_uses(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]


class LLM(Protocol):
    def complete(self, system: str, messages: list[dict], tools: list[dict], model: str | None = None) -> LLMResponse: ...


class LLMNotConfigured(Exception):
    pass


class AnthropicLLM:
    def __init__(self, api_key: str | None, default_model: str, client=None):
        if not api_key:
            raise LLMNotConfigured("ANTHROPIC_API_KEY em falta.")
        import anthropic

        self.client = client or anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=30.0)
        self.default_model = default_model

    def complete(self, system, messages, tools, model=None) -> LLMResponse:
        resp = self.client.messages.create(
            model=model or self.default_model,
            max_tokens=1024,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            tools=tools,
        )
        blocks = []
        for b in resp.content:
            if b.type == "text":
                blocks.append({"type": "text", "text": b.text})
            elif b.type == "tool_use":
                blocks.append({"type": "tool_use", "id": b.id, "name": b.name, "input": b.input})
        return LLMResponse(blocks, resp.stop_reason or "end_turn", resp.usage.input_tokens, resp.usage.output_tokens)


@dataclass
class ScriptedLLM:
    """LLM determinístico para testes: cada chamada devolve a próxima resposta da lista
    (ou o resultado de uma função que recebe as mensagens)."""
    script: list[LLMResponse | Callable[[list[dict]], LLMResponse]] = field(default_factory=list)
    calls: list[dict] = field(default_factory=list)

    def complete(self, system, messages, tools, model=None) -> LLMResponse:
        self.calls.append({"system": system, "messages": messages, "model": model})
        if not self.script:
            return LLMResponse([{"type": "text", "text": "(fim do guião)"}], "end_turn")
        item = self.script.pop(0)
        return item(messages) if callable(item) else item


_llm: LLM | None = None


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        s = get_settings()
        _llm = AnthropicLLM(s.anthropic_api_key, s.llm_model)
    return _llm


def set_llm(llm: LLM | None) -> None:
    global _llm
    _llm = llm
