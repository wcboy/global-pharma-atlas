import csv
import json
import logging
import os
from pathlib import Path


def _resolve_base_data_dir() -> str:
    """Return the canonical data sandbox root.

    Priority: BOT100_HOME env (set by chat_server / run_mcp / bot100 CLI) >
    legacy BOT_ROOT env > this file's package root. Keeping the fallback means
    `python -c "from tools_io import DataStorage"` still works without a shell
    that exports BOT100_HOME.
    """
    home = os.environ.get("BOT100_HOME") or os.environ.get("BOT_ROOT")
    if not home:
        home = str(Path(__file__).resolve().parent.parent.parent)
    return os.path.join(home, "data")


BASE_DATA_DIR = _resolve_base_data_dir()

logger = logging.getLogger("BOT100_FilesIO")

class DataStorage:
    @staticmethod
    def _secure_path(filename: str) -> str:
        """Prevent directory traversal while supporting subdirectories within data/."""
        # Resolve to absolute path within BASE_DATA_DIR
        candidate = os.path.normpath(os.path.join(BASE_DATA_DIR, filename))
        # Security: ensure resolved path is still within BASE_DATA_DIR
        if not candidate.startswith(os.path.normpath(BASE_DATA_DIR) + os.sep) and \
           candidate != os.path.normpath(BASE_DATA_DIR):
            # Fallback to basename-only (strip any path traversal)
            candidate = os.path.join(BASE_DATA_DIR, os.path.basename(filename))
            logger.warning(f"Path traversal blocked: {filename} → {candidate}")
        # Ensure parent directory exists
        parent = os.path.dirname(candidate)
        os.makedirs(parent, exist_ok=True)
        return candidate

    @staticmethod
    def write_json(filename: str, data: dict | list):
        path = DataStorage._secure_path(filename)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        logger.info(f"Wrote JSON -> {path}")

    @staticmethod
    def read_json(filename: str) -> dict | list:
        path = DataStorage._secure_path(filename)
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def write_csv(filename: str, data: list[dict], fieldnames: list[str] = None):
        if not data:
            return

        path = DataStorage._secure_path(filename)
        if not fieldnames:
            fieldnames = list(data[0].keys())

        with open(path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(data)
        logger.info(f"Wrote CSV -> {path}")

# Initialize ensuring data dir exists
os.makedirs(BASE_DATA_DIR, exist_ok=True)
