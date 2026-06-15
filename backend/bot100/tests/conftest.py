"""
BOT100 test-suite shared fixtures.

The autouse fixture below globally suppresses ProSpec Circuit Breaker
escalations so test runs do not send real Telegram / Feishu alerts.

Why it is needed:
test_ievbp_optimizations.py tries to stub OmniNotifier by writing a
tmp_path/src/connectors.py file, but the real src/connectors.py is already
cached in sys.modules from earlier imports, so `from connectors import
OmniNotifier` inside _send_escalation keeps returning the real connector.
Result: every blocked-state test (record_failure x3, force_block, ...)
sends a live "ProSpec Circuit Breaker" alert.

Monkeypatching the method on the class bypasses the sys.modules cache and
the import path entirely.
"""

from __future__ import annotations

import os
import sys

import pytest

BOT100_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BOT100_ROOT not in sys.path:
    sys.path.insert(0, BOT100_ROOT)


@pytest.fixture(autouse=True)
def _block_real_prospec_escalations(monkeypatch):
    try:
        from bot100.harness.resilience.prospec_circuit_breaker import ProSpecCircuitBreaker
    except ImportError:
        return
    monkeypatch.setattr(
        ProSpecCircuitBreaker,
        "_send_escalation",
        lambda self, message: None,
    )
