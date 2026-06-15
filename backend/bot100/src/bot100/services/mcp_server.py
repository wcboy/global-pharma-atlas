"""
BOT100 MCP Server — Entry Point

Launch the Model Context Protocol server over stdio.
Any MCP client (Antigravity, Claude Code, Cursor) can connect
to invoke BOT100's 13 tools (10 research + 3 agent-level).

Usage:
    python run_mcp.py

Integration with Antigravity:
    Add to ~/.gemini/antigravity/mcp_config.json:
    {
        "mcpServers": {
            "bot100": {
                "command": "${BOT100_HOME}/venv/bin/python3",
                "args": ["${BOT100_HOME}/run_mcp.py"],
                "env": {
                    "PYTHONPATH": "${BOT100_HOME}/src",
                    "BOT100_HOME": "${BOT100_HOME}"
                }
            }
        }
    }
"""
import os
import signal
import sys

# Ensure src/ is importable
_bot_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
sys.path.insert(0, os.path.join(_bot_root, "src"))


def _graceful_shutdown(signum, frame):
    """Handle SIGTERM/SIGINT for clean shutdown."""
    sys.stderr.write(f"[MCP] Received signal {signum}, shutting down gracefully.\n")
    sys.exit(0)


if __name__ == "__main__":
    # Register signal handlers
    signal.signal(signal.SIGTERM, _graceful_shutdown)
    signal.signal(signal.SIGINT, _graceful_shutdown)

    # Suppress noisy warnings from dependencies
    import warnings
    warnings.filterwarnings("ignore", category=UserWarning)

    from bot100.mcp_server import main
    main(bot_root=_bot_root)
