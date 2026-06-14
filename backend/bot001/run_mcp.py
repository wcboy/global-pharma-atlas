#!/usr/bin/env python3
"""
BOT001 MCP Server — Entry Point

Usage:
    python3 run_mcp.py

MCP client configuration (e.g., Goose profiles.yaml):
    extensions:
      bot001-pipeline:
        type: stdio
        cmd: python3
        args: [run_mcp.py]
"""
import os
import sys

# Ensure BOT001 root is in path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp_server import main

if __name__ == "__main__":
    main()
