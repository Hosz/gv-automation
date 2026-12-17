"""HTTP API AI provider stub (ready for Gemini API / OpenAI-compatible / Ollama HTTP)."""

from __future__ import annotations

from app.services.ai.base import AIProvider, AIRequest, AIResponse


class APIAIProvider(AIProvider):
    """Placeholder adapter for v2 HTTP API integration (Gemini / OpenAI / Ollama)."""

    def __init__(self, endpoint: str = "", model: str = "", api_key: str = "") -> None:
        self.endpoint = endpoint.strip()
        self.model = model.strip()
        self.api_key = api_key.strip()

    def is_available(self) -> bool:
        return bool(self.endpoint and self.model)

    def run(self, request: AIRequest) -> AIResponse:
        return AIResponse(
            ok=False,
            text="",
            error="HTTP API AI provider is scheduled for v2. Configure CLI mode or enable in v2.",
        )
