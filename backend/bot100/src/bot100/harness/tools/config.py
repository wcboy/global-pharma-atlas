"""Shared configuration and helpers for tool implementations."""
from __future__ import annotations

import os
import platform
import subprocess
import sys
from dataclasses import dataclass


@dataclass
class ToolConfig:
    """Paths and environment shared across tools."""
    bot_root: str
    data_dir: str
    venv_python: str

    @classmethod
    def from_defaults(cls) -> ToolConfig:
        bot_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        )
        data_dir = os.path.join(bot_root, "data")
        # Windows: venv/Scripts/python.exe  |  Unix: venv/bin/python3
        if platform.system() == "Windows":
            venv_python = os.path.join(bot_root, "venv", "Scripts", "python.exe")
        else:
            venv_python = os.path.join(bot_root, "venv", "bin", "python3")
        if not os.path.exists(venv_python):
            venv_python = sys.executable
        return cls(bot_root=bot_root, data_dir=data_dir, venv_python=venv_python)


def run_script(venv_python: str, bot_root: str, script_path: str,
               args: list | None = None, timeout: int = 600) -> dict:
    """Execute a Python script in BOT100's virtualenv."""
    cmd = [venv_python, script_path] + (args or [])
    try:
        result = subprocess.run(
            cmd, cwd=bot_root, capture_output=True, text=True, timeout=timeout,
        )
        return {
            "exit_code": result.returncode,
            "stdout": result.stdout[-2000:] if result.stdout else "",
            "stderr": result.stderr[-1000:] if result.stderr else "",
        }
    except subprocess.TimeoutExpired:
        return {"exit_code": -1, "stdout": "", "stderr": f"Timeout after {timeout}s"}
    except Exception as e:
        return {"exit_code": -1, "stdout": "", "stderr": str(e)}
