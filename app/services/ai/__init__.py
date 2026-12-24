"""AI integration layer (Antigravity `agy` CLI, generic CLIs, and HTTP API stub)."""

from app.services.ai.api_provider import APIAIProvider
from app.services.ai.base import AIProvider, AIRequest, AIResponse
from app.services.ai.cli_provider import CLIAIProvider, DEFAULT_AGY_COMMAND
from app.services.ai.tasks import (
    AI_ESCALATED_TO_ENUM,
    SHEET_LEARNING_SCHEMA,
    TICKET_EXTRACTION_SCHEMA,
    build_extract_ticket_request,
    build_polish_reply_request,
)
from app.services.ai.worker import AIWorker, create_ai_provider

__all__ = [
    "AIProvider",
    "AIRequest",
    "AIResponse",
    "AIWorker",
    "AI_ESCALATED_TO_ENUM",
    "APIAIProvider",
    "CLIAIProvider",
    "DEFAULT_AGY_COMMAND",
    "SHEET_LEARNING_SCHEMA",
    "TICKET_EXTRACTION_SCHEMA",
    "build_extract_ticket_request",
    "build_polish_reply_request",
    "create_ai_provider",
]
