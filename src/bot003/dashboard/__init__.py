"""BOT003 dashboard backend (Flask).

This package exposes the Flask app factory used by `python -m bot003.dashboard.app`
and by integration tests.
"""

from .app import create_app

__all__ = ["create_app"]
