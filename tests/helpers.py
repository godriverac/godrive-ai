from datetime import timedelta

from app.engine.llm import LLMResponse
from app.engine.tools import now_lisbon


def future(days: int, hour: int = 10) -> str:
    d = (now_lisbon() + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
    return d.strftime("%Y-%m-%dT%H:%M")


def text(t: str) -> LLMResponse:
    return LLMResponse([{"type": "text", "text": t}], "end_turn", 100, 20)


def tool(name: str, args: dict, tid: str = "t1") -> LLMResponse:
    return LLMResponse([{"type": "tool_use", "id": tid, "name": name, "input": args}], "tool_use", 100, 20)


def last_tool_result(messages: list[dict]) -> str:
    for m in reversed(messages):
        if m["role"] == "user" and isinstance(m["content"], list):
            for b in m["content"]:
                if b.get("type") == "tool_result":
                    return b["content"]
    return ""
