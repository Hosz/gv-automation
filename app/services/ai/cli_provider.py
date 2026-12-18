"""CLI subprocess AI provider with native Antigravity CLI (`agy`) print-mode, JSON schema & vision support."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from app.services.ai.base import AIProvider, AIRequest, AIResponse

DEFAULT_AGY_COMMAND = "agy --model gemini-4-hydrogen-low"

_CODE_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)```", re.IGNORECASE)


def _has_flag(tokens: list[str], *flags: str) -> bool:
    for tok in tokens:
        for flag in flags:
            if tok == flag or tok.startswith(f"{flag}="):
                return True
    return False


def _strip_bare_print_flag(tokens: list[str]) -> list[str]:
    """Remove standalone `-p` / `--print` / `--prompt` flags when present without a value."""
    cleaned: list[str] = []
    skip_next = False
    for i, tok in enumerate(tokens):
        if skip_next:
            skip_next = False
            continue
        if tok in ("-p", "--print", "--prompt"):
            if i + 1 < len(tokens) and not tokens[i + 1].startswith("-"):
                skip_next = True
            continue
        if tok.startswith(("--print=", "--prompt=", "-p=")):
            continue
        cleaned.append(tok)
    return cleaned


def _extract_json_object(raw: str) -> dict[str, Any] | None:
    """Parse a JSON object from stdout, tolerating leading log lines or markdown fences."""
    text = (raw or "").strip()
    if not text:
        return None

    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    fence = _CODE_FENCE_RE.search(text)
    if fence:
        try:
            parsed = json.loads(fence.group(1).strip())
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    for line in reversed(text.splitlines()):
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue

    first = text.find("{")
    last = text.rfind("}")
    if first != -1 and last > first:
        try:
            parsed = json.loads(text[first : last + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    return None


class CLIAIProvider(AIProvider):
    """Executes an external AI CLI command safely via subprocess without blocking the UI.

    Automatically optimizes invocation for Antigravity CLI (`agy`) using print mode (`-p`),
    `--disable-slash-commands`, `--output-format json`, `--json-schema`, and sandboxed
    `--add-dir` image staging when screenshots are attached.
    """

    def __init__(self, command: str = DEFAULT_AGY_COMMAND, timeout_seconds: int = 60) -> None:
        self.command = command.strip()
        self.timeout_seconds = timeout_seconds

    def _tokens(self) -> list[str]:
        if not self.command:
            return []
        try:
            if os.name == "nt" and "\\" in self.command:
                return [tok.strip('"') for tok in shlex.split(self.command, posix=False)]
            return shlex.split(self.command)
        except ValueError:
            return self.command.split()

    def binary_name(self) -> str:
        tokens = self._tokens()
        return Path(tokens[0]).name if tokens else ""

    def is_agy(self) -> bool:
        tokens = self._tokens()
        return bool(tokens) and Path(tokens[0]).stem.lower() == "agy"

    def is_available(self) -> bool:
        tokens = self._tokens()
        if not tokens:
            return False
        return shutil.which(tokens[0]) is not None

    def build_command_and_stdin(
        self,
        request: AIRequest,
        *,
        staged_images: list[Path] | None = None,
        add_dir: Path | None = None,
    ) -> tuple[list[str], str | None]:
        """Build the subprocess argv list and optional stdin payload for the configured CLI."""
        tokens = self._tokens()
        img_paths = [str(p) for p in staged_images] if staged_images is not None else list(request.image_paths)
        prompt = self._build_prompt(request, image_paths=img_paths)

        if self.is_agy():
            base = _strip_bare_print_flag(tokens)
            cmd = list(base)
            cmd.extend(["-p", prompt])
            if add_dir is not None:
                cmd.extend(["--add-dir", str(add_dir)])
            if not _has_flag(base, "--disable-slash-commands"):
                cmd.append("--disable-slash-commands")
            if not _has_flag(base, "--output-format"):
                cmd.extend(["--output-format", "json"])
            if not _has_flag(base, "--print-timeout"):
                cmd.extend(["--print-timeout", f"{self.timeout_seconds}s"])
            if request.json_schema is not None and not _has_flag(base, "--json-schema"):
                cmd.extend(["--json-schema", json.dumps(request.json_schema, separators=(",", ":"))])
            return cmd, None

        return tokens, prompt

    def run(self, request: AIRequest) -> AIResponse:
        if not self.is_available():
            return AIResponse(
                ok=False,
                text="",
                error=f"CLI command not found on PATH: '{self.command}'",
            )

        valid_sources = [Path(p) for p in request.image_paths if p and Path(p).is_file()]

        # Stage any attached images into an isolated temporary directory so the CLI
        # only receives read access to those exact screenshots (never ~/Downloads or workspace).
        with tempfile.TemporaryDirectory(prefix="gv_ai_stage_") as stage_str:
            stage_dir = Path(stage_str)
            staged_files: list[Path] = []
            for idx, src in enumerate(valid_sources, start=1):
                ext = src.suffix.lower() or ".png"
                dst = stage_dir / f"screenshot_{idx}{ext}"
                shutil.copy2(src, dst)
                staged_files.append(dst)

            add_dir = stage_dir if staged_files else None
            cmd, stdin_text = self.build_command_and_stdin(
                request,
                staged_images=staged_files,
                add_dir=add_dir,
            )

            resolved = shutil.which(cmd[0])
            if resolved:
                cmd = [resolved, *cmd[1:]]

            run_kwargs: dict[str, Any] = {
                "input": stdin_text,
                "stdin": subprocess.DEVNULL if stdin_text is None else None,
                "text": True,
                "encoding": "utf-8",
                "errors": "replace",
                "capture_output": True,
                "timeout": self.timeout_seconds + 8,
                "cwd": str(stage_dir),
                "check": False,
            }
            if sys.platform == "win32":
                run_kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

            t0 = time.monotonic()
            try:
                proc = subprocess.run(cmd, **run_kwargs)
            except subprocess.TimeoutExpired:
                return AIResponse(
                    ok=False,
                    text="",
                    error=f"CLI timed out after {self.timeout_seconds}s",
                )
            except OSError as exc:
                return AIResponse(ok=False, text="", error=str(exc))

        elapsed = time.monotonic() - t0
        stdout = (proc.stdout or "").strip()
        stderr = (proc.stderr or "").strip()

        if self.is_agy():
            return self._parse_agy_output(proc.returncode, stdout, stderr, elapsed, request)

        if proc.returncode != 0:
            return AIResponse(
                ok=False,
                text=stdout,
                error=stderr or f"Exited with status {proc.returncode}",
                duration_seconds=elapsed,
            )

        structured: dict[str, Any] | None = None
        if request.json_schema is not None:
            structured = _extract_json_object(stdout)
            if structured is None:
                return AIResponse(
                    ok=False,
                    text=stdout,
                    error="CLI returned text that could not be parsed as JSON.",
                    duration_seconds=elapsed,
                )

        return AIResponse(
            ok=True,
            text=stdout,
            structured_output=structured,
            duration_seconds=elapsed,
            raw_metadata={"cli": self.binary_name()},
        )

    def _parse_agy_output(
        self,
        returncode: int,
        stdout: str,
        stderr: str,
        elapsed: float,
        request: AIRequest,
    ) -> AIResponse:
        envelope = _extract_json_object(stdout)
        if envelope is not None and ("status" in envelope or "response" in envelope):
            status = str(envelope.get("status", "")).upper()
            duration = envelope.get("duration_seconds")
            dur_val = float(duration) if isinstance(duration, (int, float)) else elapsed

            meta: dict[str, str] = {"cli": "agy"}
            if envelope.get("conversation_id"):
                meta["conversation_id"] = str(envelope["conversation_id"])
            usage = envelope.get("usage")
            if isinstance(usage, dict) and usage.get("total_tokens") is not None:
                meta["total_tokens"] = str(usage["total_tokens"])

            if returncode != 0 or (status and status != "SUCCESS"):
                err_msg = (
                    str(envelope.get("error") or envelope.get("message") or stderr).strip()
                    or f"agy exited with status {status or returncode}"
                )
                return AIResponse(
                    ok=False,
                    text=str(envelope.get("response", "")).strip(),
                    error=err_msg,
                    duration_seconds=dur_val,
                    raw_metadata=meta,
                )

            response_text = str(envelope.get("response", "")).strip()
            structured = envelope.get("structured_output")
            if not isinstance(structured, dict) and request.json_schema is not None:
                structured = _extract_json_object(response_text)

            if request.json_schema is not None and not isinstance(structured, dict):
                return AIResponse(
                    ok=False,
                    text=response_text,
                    error="agy succeeded but did not return valid structured JSON output.",
                    duration_seconds=dur_val,
                    raw_metadata=meta,
                )

            return AIResponse(
                ok=True,
                text=response_text,
                structured_output=structured if isinstance(structured, dict) else None,
                duration_seconds=dur_val,
                raw_metadata=meta,
            )

        if returncode != 0:
            return AIResponse(
                ok=False,
                text=stdout,
                error=stderr or f"agy exited with status {returncode}",
                duration_seconds=elapsed,
                raw_metadata={"cli": "agy"},
            )
        structured_fb = _extract_json_object(stdout) if request.json_schema is not None else None
        return AIResponse(
            ok=True,
            text=stdout,
            structured_output=structured_fb,
            duration_seconds=elapsed,
            raw_metadata={"cli": "agy"},
        )

    @staticmethod
    def _build_prompt(request: AIRequest, *, image_paths: list[str] | None = None) -> str:
        parts: list[str] = []
        if request.system_prompt.strip():
            parts.append(request.system_prompt.strip())
        else:
            parts.append(f"Task: {request.task}")

        ctx_lines = [f"- {k}: {v}" for k, v in request.context.items() if v]
        if ctx_lines:
            parts.append("Context:\n" + "\n".join(ctx_lines))

        imgs = image_paths if image_paths is not None else list(request.image_paths)
        if imgs:
            img_lines = "\n".join(f"- {p}" for p in imgs)
            parts.append(
                "Attached Screenshots (inspect every image below via read_file before answering):\n"
                + img_lines
            )

        if request.user_input.strip():
            parts.append("Input:\n" + request.user_input.strip())

        return "\n\n".join(parts)
