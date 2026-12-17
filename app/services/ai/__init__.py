"""Pluggable AI provider architecture (v2 ready — CLI subprocess or HTTP API)."""

from app.services.ai.api_provider import APIAIProvider
from app.services.ai.base import AIProvider, AIRequest, AIResponse
from app.services.ai.cli_provider import CLIAIProvider

__all__ = ["AIProvider", "AIRequest", "AIResponse", "CLIAIProvider", "APIAIProvider"]
