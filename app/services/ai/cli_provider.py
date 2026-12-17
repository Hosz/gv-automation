"""CLI subprocess AI provider (ready for `gemini`, `claude`, `ollama`, or custom scripts)."""

from __future__ import annotations

import shlex
import shutil
import subprocess

from app.services.ai.base import AIProvider, AIRequest, AIResponse


class CLIAIProvider(AIProvider):
    """Executes an external AI CLI command safely via subprocess without blocking UI."""

    def __init__(self, command: str = "gemini", timeout_seconds: int = 45) -> None:
        self.command = command.strip()
        self.timeout_seconds = timeout_seconds

    def is_available(self) -> bool:
        if not self.command:
            return False
        binary = shlex.split(self.command)[0]
        return shutil.which(binary) is not None

    def run(self, request: AIRequest) -> AIResponse:
        if not self.is_available():
            return AIResponse(
                ok=False,
                text="",
                error=f"CLI command not found on PATH: '{self.command}'",
            )
        prompt = self._build_prompt(request)
        try:
            proc = subprocess.run(
                shlex.split(self.command),
                input=prompt,
                text=True,
                capture_output=True,
                timeout=self.timeout_seconds,
                check=False,
            )
            if proc.returncode != 0:
                return AIResponse(
                    ok=False,
                    text=proc.stdout.strip(),
                    error=proc.stderr.strip() or f"Exited with status {proc.returncode}",
                )
            return AIResponse(ok=True, text=proc.stdout.strip())
        except subprocess.TimeoutExpired:
            return AIResponse(
                ok=False,
                text="",
                error=f"CLI timed out after {self.timeout_seconds}s",
            )
        except OSError as exc:
            return AIResponse(ok=False, text="", error=str(exc))

    @staticmethod
    def _build_prompt(request: AIRequest) -> str:
        ctx_lines = [f"{k}: {v}" for k, v in request.context.items() if v]
        ctx_block = "\n".join(ctx_lines)
        return (
            f"Task: {request.task}\n"
            f"Context:\n{ctx_block}\n\n"
            f"Input:\n{request.user_input}\n"
        )
