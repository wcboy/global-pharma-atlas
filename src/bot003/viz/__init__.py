"""Visualization package.

Sets matplotlib backend to ``Agg`` at import time so chart code can
run headlessly (tests, MCP server, CI). Submodules lazily import
``matplotlib.pyplot`` after this runs.
"""

from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
