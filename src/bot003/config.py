"""Centralized runtime configuration. Reads .env via python-dotenv.

This module is the ONLY place in src/bot003/ that touches os.environ.
All other modules consume the Settings dataclass.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Load .env once at import time
load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parents[2]  # BOT003/
# Post-merge: BOT001 + BOT002 are in-repo backend modules; data lives in
# BOT003/data/. The DB is BOT002's warehouse, dropped at data/04_warehouse/.
DEFAULT_DATA_ROOT = (PROJECT_ROOT / "data").resolve()
DEFAULT_DB_PATH = str(DEFAULT_DATA_ROOT / "04_warehouse" / "master_database_v3.duckdb")
DEFAULT_BOT001_ROOT = (PROJECT_ROOT / "backend" / "bot001").resolve()
DEFAULT_EVIDENCE_EXPORT_DIR = (
    PROJECT_ROOT.parent / "05_Drafts" / "chapters_v4" / "evidence_inbox"
).resolve()
# Reference data CSVs — owned by Settings (T2.6). Previously fx.py / ppp.py
# each read os.environ.get("BOT003_FX_CSV" / "BOT003_PPP_CSV") at import time,
# which violated the "config.py is the only module that touches os.environ"
# invariant declared at the top of this file. Now those modules consume
# SETTINGS.fx_csv / SETTINGS.ppp_csv.
DEFAULT_FX_CSV = (DEFAULT_DATA_ROOT / "WASHED_DATA" / "003_PR.csv").resolve()
DEFAULT_PPP_CSV = (DEFAULT_DATA_ROOT / "WASHED_DATA" / "003_PPP.csv").resolve()


@dataclass(frozen=True)
class Settings:
    bot002_db_path: str
    dashboard_host: str
    dashboard_port: int
    cors_origins: list[str]
    output_dir: Path
    log_dir: Path
    expose_db_metrics: bool
    bot001_root: Path
    bot001_python: str
    data_root: Path
    pipeline_enabled: bool
    evidence_export_dir: Path
    fx_csv: Path
    ppp_csv: Path
    log_level: str
    data_search_dirs: list[Path] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> Settings:
        output_dir = Path(os.environ.get("BOT003_OUTPUT_DIR", PROJECT_ROOT / "output")).resolve()
        log_dir = Path(os.environ.get("BOT003_LOG_DIR", PROJECT_ROOT / "logs")).resolve()
        cors = [
            o.strip() for o in os.environ.get("BOT003_CORS_ORIGINS", "").split(",") if o.strip()
        ]
        bot001_root = Path(os.environ.get("BOT001_ROOT", str(DEFAULT_BOT001_ROOT))).resolve()
        data_root = Path(os.environ.get("BOT003_DATA_ROOT", str(DEFAULT_DATA_ROOT))).resolve()
        evidence_export_dir = Path(
            os.environ.get("BOT003_EVIDENCE_EXPORT_DIR", str(DEFAULT_EVIDENCE_EXPORT_DIR))
        ).resolve()
        fx_csv = Path(os.environ.get("BOT003_FX_CSV", str(DEFAULT_FX_CSV))).resolve()
        ppp_csv = Path(os.environ.get("BOT003_PPP_CSV", str(DEFAULT_PPP_CSV))).resolve()
        log_level = os.environ.get("BOT003_LOG_LEVEL", "INFO").upper()
        # Prefer BOT001's own venv interpreter so dispatcher.py picks up its deps
        # (pandas, requests, etc.). Fall back to "python3" on PATH.
        venv_py = bot001_root / ".venv" / "bin" / "python3"
        bot001_python = os.environ.get(
            "BOT001_PYTHON", str(venv_py) if venv_py.exists() else "python3"
        )
        return cls(
            bot002_db_path=os.environ.get("BOT002_DB_PATH", DEFAULT_DB_PATH),
            dashboard_host=os.environ.get("BOT003_DASHBOARD_HOST", "127.0.0.1"),
            dashboard_port=int(os.environ.get("BOT003_DASHBOARD_PORT", "5001")),
            cors_origins=cors,
            output_dir=output_dir,
            log_dir=log_dir,
            expose_db_metrics=os.environ.get("BOT003_EXPOSE_DB_METRICS", "true").lower() == "true",
            bot001_root=bot001_root,
            bot001_python=bot001_python,
            data_root=data_root,
            pipeline_enabled=os.environ.get("BOT003_PIPELINE_ENABLED", "true").lower() == "true",
            evidence_export_dir=evidence_export_dir,
            fx_csv=fx_csv,
            ppp_csv=ppp_csv,
            log_level=log_level,
            data_search_dirs=[output_dir, PROJECT_ROOT / "tests" / "fixtures"],
        )


SETTINGS = Settings.from_env()
