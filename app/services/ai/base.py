"""Abstract interface for future AI integrations (CLI or HTTP API)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class AIRequest:
    task: str  # e.g. "polish_reply", "extract_ticket_fields", "suggest_scenario"
    user_input: str
    context: dict[str, str] = field(default_factory=dict)


@dataclass
class AIResponse:
    ok: bool
    text: str
    error: str = ""
    raw_metadata: dict[str, str] = field(default_factory=dict)


class AIProvider(ABC):
    """Contract implemented by both CLI-based and API-based AI backends."""

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if the configured backend is reachable / installed."""

    @abstractmethod
    def run(self, request: AIRequest) -> AIResponse:
        """Execute a prompt synchronously (designed to run inside a QThread worker)."""
