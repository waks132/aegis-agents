from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(slots=True)
class ToolSpec:
    """A tool advertised to the model."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(slots=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(slots=True)
class LLMResponse:
    """A single model turn: either a final answer (text) or tool calls to execute."""

    text: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    stop_reason: str = "end"
    usage: dict[str, int] = field(default_factory=dict)

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


class LLMProvider(Protocol):
    """Provider-agnostic chat+tools interface.

    `messages` is a provider-neutral transcript of dicts:
      {"role": "user"|"assistant"|"tool", "content": str,
       "tool_calls": [ToolCall], "tool_call_id": str, "name": str}
    Adapters translate this to/from the vendor wire format.
    """

    async def complete(
        self, *, system: str, messages: list[dict[str, Any]], tools: list[ToolSpec]
    ) -> LLMResponse: ...
