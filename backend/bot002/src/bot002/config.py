"""Centralized configuration — secrets from .env only."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_HERE = Path(__file__).resolve()
PROJECT_ROOT = _HERE.parents[2]  # BOT003/backend/bot002/
# Post-merge: canonical data lake lives at BOT003/data/. PROJECT_ROOT.parents[1] == BOT003/.
BOT003_ROOT = PROJECT_ROOT.parents[1]
load_dotenv(PROJECT_ROOT / ".env")
load_dotenv(BOT003_ROOT / ".env", override=False)


def _require(name: str) -> str:
    val = os.getenv(name)
    if not val:
        raise RuntimeError(f"Missing required env: {name}. See .env.example")
    return val


MINIMAX_API_KEY_CHAT = _require("MINIMAX_API_KEY_CHAT")
MINIMAX_API_KEY_RETRIEVAL = _require("MINIMAX_API_KEY_RETRIEVAL")
MINIMAX_API_KEY_BACKUP = os.getenv("MINIMAX_API_KEY_BACKUP", MINIMAX_API_KEY_CHAT)
MODELARTS_API_KEY = _require("MODELARTS_API_KEY")

LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.minimaxi.com/v1")
MODELARTS_BASE_URL = os.getenv("MODELARTS_BASE_URL", "https://api.modelarts-maas.com/v1")

BOT002_DATA_ROOT = Path(os.getenv("BOT002_DATA_ROOT", BOT003_ROOT / "data"))

LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "4096"))
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.7"))
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "40"))

CHAT_MODELS = ["MiniMax-M2.7"]


def _mask(v: str) -> str:
    return (v[:4] + "****") if v else "(missing)"


def log_safe_config() -> dict:
    return {
        "MINIMAX_API_KEY_CHAT": _mask(MINIMAX_API_KEY_CHAT),
        "MINIMAX_API_KEY_RETRIEVAL": _mask(MINIMAX_API_KEY_RETRIEVAL),
        "MINIMAX_API_KEY_BACKUP": _mask(MINIMAX_API_KEY_BACKUP),
        "MODELARTS_API_KEY": _mask(MODELARTS_API_KEY),
        "LLM_BASE_URL": LLM_BASE_URL,
        "MODELARTS_BASE_URL": MODELARTS_BASE_URL,
        "BOT002_DATA_ROOT": str(BOT002_DATA_ROOT),
    }
