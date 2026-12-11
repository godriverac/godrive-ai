"""Verifica o adaptador Anthropic sem rede: pedido bem formado e resposta bem interpretada."""
import json

import anthropic

try:  # versões recentes do SDK usam o pacote httpx2
    import httpx2 as httpx
except ImportError:  # pragma: no cover
    import httpx

from app.engine.llm import AnthropicLLM
from app.engine.tools import TOOL_DEFINITIONS


def test_anthropic_adapter_request_and_parse():
    seen = {}

    def handler(request: httpx.Request):
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5",
            "content": [{"type": "text", "text": "Vou verificar."},
                        {"type": "tool_use", "id": "tu_1", "name": "list_stations", "input": {}}],
            "stop_reason": "tool_use", "stop_sequence": None,
            "usage": {"input_tokens": 1200, "output_tokens": 40}})

    client = anthropic.Anthropic(api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    llm = AnthropicLLM("test", "claude-sonnet-5-5", client=client)
    r = llm.complete("SYSTEM", [{"role": "user", "content": "Olá"}], TOOL_DEFINITIONS)
    assert r.text == "Vou verificar." and r.tool_uses[0]["name"] == "list_stations"
    assert r.input_tokens == 1200 and r.output_tokens == 40
    body = seen["body"]
    assert body["model"] == "claude-sonnet-5-5" and len(body["tools"]) == len(TOOL_DEFINITIONS)
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
