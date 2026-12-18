"""Abstract interface for AI integrations (CLI subprocess or HTTP API)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AIRequest:
    task: str  # e.g. "polish_reply", "extract_ticket_fields"
    user_input: str
    context: dict[str, str] = field(default_factory=dict)
    system_prompt: str = ""
    json_schema: dict[str, Any] | None = None
    image_paths: list[str] = field(default_factory=list)


@dataclass
class AIResponse:
    ok: bool
    text: str
    error: str = ""
    structured_output: dict[str, Any] | None = None
    duration_seconds: float | None = None
    raw_metadata: dict[str, str] = field(default_factory=dict)


class AIProvider(ABC):
    """Contract implemented by both CLI-based and API-based AI backends."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the configured backend is reachable / installed."""

    @abstractmethod
    def run(self, request: AIRequest) -> AIResponse:
        """Execute a prompt synchronously (designed to run inside a QThread worker)."""
