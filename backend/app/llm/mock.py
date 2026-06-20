from __future__ import annotations

from typing import Any

from app.llm.base import LLMResponse, ToolCall, ToolSpec


class MockProvider:
    """Deterministic, key-free "brain" for dev/tests/offline demos.

    Behaviour: if tools are available and none has been called yet this run, it calls
    the first tool (filling required string fields from the goal). Once a tool result is
    present, it returns a final textual answer. This exercises the full agent loop
    (reason -> tool -> observe -> answer) without any network or API key.
    """

    def __init__(self, model: str = "mock-1"):
        self.model = model

    async def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]
    ) -> LLMResponse:
        goal = next((m["content"] for m in messages if m.get("role") == "user"), "")
        tool_results = [m for m in messages if m.get("role") == "tool"]

        if tools and not tool_results:
            spec = tools[0]
            args = self._fill_args(spec, goal)
            return LLMResponse(
                tool_calls=[ToolCall(id="call_1", name=spec.name, arguments=args)],
                stop_reason="tool_use",
                usage={"input_tokens": 10, "output_tokens": 5},
            )

        observed = tool_results[-1]["content"] if tool_results else "(no tools used)"
        return LLMResponse(
            text=f"Goal handled. Tool observation: {observed}",
            stop_reason="end",
            usage={"input_tokens": 12, "output_tokens": 8},
        )

    @staticmethod
    def _fill_args(spec: ToolSpec, goal: str) -> dict[str, Any]:
        schema = spec.input_schema or {}
        props = schema.get("properties", {})
        required = schema.get("required", list(props.keys()))
        args: dict[str, Any] = {}
        for name in required:
            prop = props.get(name, {})
            args[name] = goal if prop.get("type", "string") == "string" else None
        return args
