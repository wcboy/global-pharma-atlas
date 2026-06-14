from __future__ import annotations

import asyncio
import json
import os
import shutil
import signal
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any


class CodexAuthError(RuntimeError):
    pass


class CodexExecutionError(RuntimeError):
    pass


_STRIPPED_ENV = {
    "OPENAI_API_KEY",
    "OPENAI_BASE_URL",
    "BOT050_LLM_API_KEY",
    "BOT050_LLM_BASE_URL",
    "BOT050_MIMO_API_KEY",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
}


@dataclass(frozen=True)
class CodexLocalSettings:
    command: str = "codex"
    model: str = "gpt-5.5"
    timeout_seconds: int = 300


_TRANSIENT_CODEX_ERROR_MARKERS = (
    "state db discrepancy",
    "stream disconnected",
    "retrying sampling request",
    "Codex output did not contain a structured extraction result",
)


def ensure_chatgpt_login_status(stdout: str) -> None:
    if "Logged in using ChatGPT" not in stdout:
        raise CodexAuthError("Local Codex must be logged in using ChatGPT subscription credentials")


def sanitized_codex_env() -> dict[str, str]:
    return {key: value for key, value in os.environ.items() if key not in _STRIPPED_ENV}


def build_codex_command(
    *, settings: CodexLocalSettings, repo_root: Path, output_schema: Path
) -> list[str]:
    return [
        settings.command,
        "--disable",
        "plugins",
        "--ask-for-approval",
        "never",
        "exec",
        "--ignore-user-config",
        "--ignore-rules",
        "--ephemeral",
        "--model",
        settings.model,
        "--cd",
        str(repo_root),
        "--sandbox",
        "read-only",
        "--json",
        "-",
    ]


def write_prompt_bundle(
    job_dir: Path, *, prompt: str, attachments: list[dict[str, Any]]
) -> Path:
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "attachments.json").write_text(
        json.dumps(attachments, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    prompt_path = job_dir / "prompt.md"
    prompt_path.write_text(prompt, encoding="utf-8")
    return prompt_path


def _extract_result_object(value: Any) -> dict[str, Any] | None:
    if isinstance(value, dict):
        if "summary" in value and ("operations" in value or "facts" in value):
            return value
        for key in (
            "item",
            "message",
            "content",
            "text",
            "output",
            "last_message",
            "response",
            "data",
        ):
            nested = value.get(key)
            if nested is None:
                continue
            found = _extract_result_object(nested)
            if found is not None:
                return found
        return None
    if isinstance(value, list):
        for item in reversed(value):
            found = _extract_result_object(item)
            if found is not None:
                return found
        return None
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        return _extract_result_object(parsed)
    return None


def _parse_codex_stdout(stdout: str) -> dict[str, Any]:
    direct = _extract_result_object(stdout)
    if direct is not None:
        return direct

    candidates: list[Any] = []
    for line in stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            candidates.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    for candidate in reversed(candidates):
        found = _extract_result_object(candidate)
        if found is not None:
            return found

    raise CodexExecutionError("Codex output did not contain a structured extraction result")


def _is_transient_codex_error(message: str) -> bool:
    return any(marker in message for marker in _TRANSIENT_CODEX_ERROR_MARKERS)


async def _kill_process_tree(proc: asyncio.subprocess.Process) -> None:
    if proc.returncode is not None:
        return
    if os.name == "nt":  # pragma: no cover - BOT050 local dev is Unix-like.
        proc.terminate()
    else:
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)
    try:
        await asyncio.wait_for(proc.wait(), timeout=5)
        return
    except TimeoutError:
        pass
    if os.name == "nt":  # pragma: no cover
        proc.kill()
    else:
        with suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
    with suppress(Exception):
        await proc.wait()


async def run_codex_job(
    *,
    settings: CodexLocalSettings,
    repo_root: Path,
    prompt_path: Path,
    output_schema: Path,
) -> dict[str, Any]:
    command = build_codex_command(
        settings=settings,
        repo_root=repo_root,
        output_schema=output_schema,
    )
    prompt = prompt_path.read_text(encoding="utf-8")
    max_attempts = 3
    last_error: CodexExecutionError | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            proc = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(repo_root),
                env=sanitized_codex_env(),
                start_new_session=True,
            )
        except FileNotFoundError as exc:
            raise CodexExecutionError(f"Codex CLI not found: {settings.command}") from exc

        stdout_task = asyncio.create_task(
            proc.stdout.read() if proc.stdout else asyncio.sleep(0, b"")
        )
        stderr_task = asyncio.create_task(
            proc.stderr.read() if proc.stderr else asyncio.sleep(0, b"")
        )
        try:
            if proc.stdin is not None:
                proc.stdin.write(prompt.encode("utf-8"))
                await proc.stdin.drain()
                proc.stdin.close()
                await proc.stdin.wait_closed()
            await asyncio.wait_for(proc.wait(), timeout=settings.timeout_seconds)
        except TimeoutError as exc:
            await _kill_process_tree(proc)
            stdout, stderr = await asyncio.gather(stdout_task, stderr_task)
            stdout_text = stdout.decode("utf-8", errors="replace")
            stderr_text = stderr.decode("utf-8", errors="replace")
            message = (
                f"Codex execution exceeded {settings.timeout_seconds}s\n"
                f"{stderr_text.strip() or stdout_text.strip()}"
            ).strip()
            raise CodexExecutionError(message) from exc
        finally:
            if proc.returncode is None:
                await _kill_process_tree(proc)

        stdout, stderr = await asyncio.gather(stdout_task, stderr_task)

        stdout_text = stdout.decode("utf-8", errors="replace")
        stderr_text = stderr.decode("utf-8", errors="replace")
        if proc.returncode != 0:
            message = stderr_text.strip() or stdout_text.strip() or "codex exec failed"
            last_error = CodexExecutionError(message)
            if attempt < max_attempts and _is_transient_codex_error(message):
                await asyncio.sleep(min(10, attempt * 2))
                continue
            raise last_error

        try:
            return _parse_codex_stdout(stdout_text)
        except CodexExecutionError as exc:
            last_error = exc
            if attempt < max_attempts and _is_transient_codex_error(str(exc)):
                await asyncio.sleep(min(10, attempt * 2))
                continue
            raise

    if last_error is not None:
        raise last_error
    raise CodexExecutionError("codex exec failed")


async def check_codex_login(command: str = "codex") -> None:
    resolved = shutil.which(command)
    if resolved is None:
        raise CodexAuthError(f"Codex CLI not found: {command}")

    proc = await asyncio.create_subprocess_exec(
        resolved,
        "login",
        "status",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=sanitized_codex_env(),
    )
    stdout, stderr = await proc.communicate()
    stdout_text = stdout.decode("utf-8", errors="replace")
    stderr_text = stderr.decode("utf-8", errors="replace")
    if proc.returncode != 0:
        message = stderr_text or stdout_text or "codex login status failed"
        raise CodexAuthError(message)
    ensure_chatgpt_login_status(stdout_text + stderr_text)
