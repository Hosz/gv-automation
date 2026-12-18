"""Asynchronous QThread worker & provider factory for non-blocking AI CLI/API calls."""

from __future__ import annotations

from PySide6.QtCore import QObject, QThread, Signal

from app.db.models import AppSettings
from app.services.ai.api_provider import APIAIProvider
from app.services.ai.base import AIProvider, AIRequest, AIResponse
from app.services.ai.cli_provider import CLIAIProvider, DEFAULT_AGY_COMMAND


def create_ai_provider(settings: AppSettings, timeout_seconds: int = 60) -> AIProvider:
    """Instantiate the configured AIProvider (CLI subprocess or HTTP API) from AppSettings."""
    if settings.ai_mode == "api":
        return APIAIProvider(
            endpoint=settings.ai_api_endpoint,
            model=settings.ai_api_model,
        )
    cmd = (settings.ai_cli_command or "").strip() or DEFAULT_AGY_COMMAND
    return CLIAIProvider(command=cmd, timeout_seconds=timeout_seconds)


class AIWorker(QThread):
    """Runs an AIProvider request on a background QThread without blocking the Qt UI."""

    completed = Signal(object)  # emits AIResponse

    def __init__(
        self,
        provider: AIProvider,
        request: AIRequest,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._provider = provider
        self._request = request

    def run(self) -> None:  # type: ignore[override]
        try:
            res = self._provider.run(self._request)
        except Exception as exc:  # pragma: no cover - defensive guard
            res = AIResponse(ok=False, text="", error=str(exc))
        self.completed.emit(res)
