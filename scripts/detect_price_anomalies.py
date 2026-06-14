#!/usr/bin/env python3
"""CLI wrapper for BOT003 comparable-unit-price anomaly scans.

The detector itself lives next to this wrapper as ``price_anomaly_detector``.
Both files were moved out of ``src/bot003/qa/`` in 2026-05 to keep the core
``bot003`` package focused on the runtime query/MCP/Flask/viz surfaces; the
detector is a one-off CLI diagnostic, not part of the runtime API.
"""

import sys
from pathlib import Path

# Allow `from price_anomaly_detector import ...` when this wrapper is invoked
# directly (e.g. `python scripts/detect_price_anomalies.py ...`). Editable
# installs of bot003 already expose the helper modules via PYTHONPATH from
# ``pyproject.toml [tool.pytest.ini_options].pythonpath``, but a freshly
# cloned tree wouldn't have ``scripts/`` on sys.path yet.
_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from price_anomaly_detector import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
