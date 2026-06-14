"""Flask app factory for the BOT003 dashboard backend.

Hardening applied:
- CORS: explicit origin allowlist from SETTINGS.cors_origins (no wildcard).
- Security headers on every response (CSP / X-Frame-Options / X-Content-Type-Options).
- Runs with debug=False in production.
- ``bot003.dashboard`` logger is configured once at app creation so route-level
  ``logger.exception(...)`` calls show up in stderr (dev) and `logs/` (deploy).
"""

from __future__ import annotations

import logging

from flask import Flask
from flask_cors import CORS

from bot003.config import SETTINGS


def _configure_dashboard_logging() -> None:
    """Idempotent default config for the ``bot003.dashboard`` logger tree.

    Only installs a handler the first time it's called and only when no
    upstream logging config (e.g. a deployment's logging.fileConfig) has
    already attached one. Honours ``BOT003_LOG_LEVEL`` env, default INFO.
    """
    logger = logging.getLogger("bot003.dashboard")
    if logger.handlers:
        # Test harness, gunicorn, or a deployment-level handler already
        # configured us — leave them alone.
        return
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S%z",
        )
    )
    logger.addHandler(handler)
    # log level is owned by Settings so the "config.py is the only os.environ
    # consumer in src/bot003/" invariant stays clean (T2.6).
    logger.setLevel(getattr(logging, SETTINGS.log_level, logging.INFO))
    # Don't propagate to root — Flask's default handler would double-emit.
    logger.propagate = False


def _probe_warehouse_once() -> None:
    """Log warehouse availability at startup.

    Doesn't fail the app — the dashboard still boots without a warehouse so
    operators can hit ``/api/health`` and see a structured 503 explaining
    what's missing. Just emits one log line at startup so the operator can
    diagnose without curling first.
    """
    from pathlib import Path

    logger = logging.getLogger("bot003.dashboard")
    db_path = SETTINGS.bot002_db_path
    if Path(db_path).exists():
        logger.info("warehouse probe: ok (path=%s)", db_path)
    else:
        logger.warning(
            "warehouse probe: missing (path=%s) — /api/* will return 503 "
            "with reason=warehouse_missing until the file is restored",
            db_path,
        )


def create_app() -> Flask:
    _configure_dashboard_logging()
    _probe_warehouse_once()
    # Recover any in-progress pipeline runs (T2.5). If Flask restarted while
    # backend/bot001/etl/dispatcher.py was still running, the subprocess pid
    # outlives our process and we can pick it back up via the state file at
    # log_dir/pipeline/<run_id>.json. Safe to call unconditionally.
    from .routes.archive import init_pipeline_state

    init_pipeline_state()

    app = Flask(__name__)

    from .request_id import register_request_id_hooks

    register_request_id_hooks(app)

    # CORS: restrict to configured origins. If none set, flask-cors will emit no
    # Access-Control-Allow-Origin header — which is what we want (no wildcard).
    CORS(app, origins=SETTINGS.cors_origins or [])

    @app.after_request
    def _security_headers(resp):
        resp.headers["Content-Security-Policy"] = "default-src 'self'"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    # Register blueprints
    from .routes import register_all

    register_all(app)

    return app


def main() -> None:
    app = create_app()
    app.run(
        host=SETTINGS.dashboard_host,
        port=SETTINGS.dashboard_port,
        debug=False,
        use_reloader=False,
    )


if __name__ == "__main__":
    main()
