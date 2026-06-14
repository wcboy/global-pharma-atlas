#!/usr/bin/env python3
"""
BOT001 MCP Server — Expose pipeline capabilities as MCP tools.

Implements MCP JSON-RPC over stdio transport (zero external dependencies).
Any MCP client (Goose, Antigravity, Claude Code) can connect and invoke
BOT001's ETL pipeline tools directly.

Protocol: MCP 2024-11-05 (JSON-RPC 2.0 over stdio)
Transport: stdin/stdout (line-delimited JSON)

Tools:
  - pipeline_health_check: 10-country data health status
  - data_freshness: Days since last update per country
  - run_country_etl: Execute ETL for a specific country
  - run_full_update: Execute full pipeline update script
  - list_raw_files: List raw data files for a country
  - read_etl_log: Read ETL dispatch log

Usage:
    # As a subprocess (Goose / IDE integration):
    python3 mcp_server.py

    # In Goose profiles.yaml:
    extensions:
      bot001-pipeline:
        type: stdio
        cmd: python3
        args: [mcp_server.py]
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# 合法国家代码：2+ 个大写字母，可含下划线（例: AU, UK, CA_BC）。
# 过滤掉 002_FR(2).csv / 002_.csv 这类历史遗留污染
_COUNTRY_CODE_RE = re.compile(r"^[A-Z][A-Z_]+$")

# ---------------------------------------------------------------------------
#  Bootstrap paths
# ---------------------------------------------------------------------------

BOT_DIR = os.path.dirname(os.path.abspath(__file__))
ETL_DIR = os.path.join(BOT_DIR, "etl")
DATA_DIR = os.path.join(BOT_DIR, "data")
WASHED_DIR = os.path.join(DATA_DIR, "WASHED_DATA")
RAW_DIR = os.path.join(DATA_DIR, "RAW_DATA")

# Add ETL directory to path for imports
sys.path.insert(0, BOT_DIR)

# Logging — stderr only (stdout reserved for MCP JSON-RPC)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [BOT001_MCP] %(levelname)s %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("BOT001_MCP")

# ---------------------------------------------------------------------------
#  MCP Protocol Constants
# ---------------------------------------------------------------------------

MCP_PROTOCOL_VERSION = "2024-11-05"

# JSON-RPC error codes
PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603

# ---------------------------------------------------------------------------
#  Tool Definitions
# ---------------------------------------------------------------------------

TOOL_DEFINITIONS = [
    {
        "name": "pipeline_health_check",
        "description": (
            "Run a comprehensive health check on all 10 countries' ETL pipeline. "
            "Returns per-country status (ok/warning/error), row counts, column counts, "
            "file modification times, and an overall health assessment. "
            "Use this to diagnose pipeline issues before running updates."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "quiet": {
                    "type": "boolean",
                    "description": "If true, suppress console output and return JSON only. Default: true"
                }
            },
        },
    },
    {
        "name": "data_freshness",
        "description": (
            "Check how many days have passed since each country's WASHED_DATA CSV "
            "was last updated. Returns a sorted list from most stale to freshest. "
            "Use this to decide which countries need updating."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "threshold_days": {
                    "type": "integer",
                    "description": "Only return countries stale for more than N days. Default: 0 (all)"
                }
            },
        },
    },
    {
        "name": "run_country_etl",
        "description": (
            "Execute the ETL pipeline for a specific country. "
            "This runs the dispatcher which processes raw data files and produces "
            "the cleaned 002_{country}.csv output. "
            "Countries: AU, CA_BC, CN, DE, FR, IT, JP, KR, TW, UK, US"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "country": {
                    "type": "string",
                    "description": "Country code (e.g., AU, UK, US, CN, JP, DE, FR, IT, KR, TW, CA_BC)",
                    "enum": ["AU", "CA_BC", "CN", "DE", "FR", "IT", "JP", "KR", "TW", "UK", "US"],
                }
            },
            "required": ["country"],
        },
    },
    {
        "name": "run_full_update",
        "description": (
            "Execute the full pipeline update script (run_all_updates.sh). "
            "This runs scrapers for all countries, followed by ETL processing. "
            "WARNING: This is a long-running operation (10-30 minutes). "
            "Use run_country_etl for targeted updates instead."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "dry_run": {
                    "type": "boolean",
                    "description": "If true, only report what would be done without executing. Default: false"
                }
            },
        },
    },
    {
        "name": "list_raw_files",
        "description": (
            "List all raw data files for a specific country in the RAW_DATA directory. "
            "Returns filenames, sizes, and modification dates. "
            "Use this to verify new data has been downloaded before running ETL."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "country": {
                    "type": "string",
                    "description": "Country code (e.g., AU, UK, US). Maps to RAW_DATA/{country}/ directory.",
                }
            },
            "required": ["country"],
        },
    },
    {
        "name": "read_etl_log",
        "description": (
            "Read the ETL dispatch log to see recent pipeline execution history. "
            "Returns timestamped entries showing which modules were processed, "
            "their status, and any errors encountered."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "last_n": {
                    "type": "integer",
                    "description": "Return only the last N log entries. Default: 20"
                }
            },
        },
    },
]

# ---------------------------------------------------------------------------
#  Tool Implementations
# ---------------------------------------------------------------------------

def _exec_health_check(args: Dict) -> Dict:
    """Run pipeline health check via etl/health_check.py.
    
    CRITICAL: health_check.py uses print() which would corrupt the MCP
    stdio transport. We temporarily redirect stdout to devnull during execution.
    """
    try:
        from etl.health_check import run_health_check

        # Protect stdout from health_check's print() calls
        saved_stdout = sys.stdout
        sys.stdout = open(os.devnull, "w")
        try:
            report, exit_code = run_health_check(quiet=True)
        finally:
            sys.stdout.close()
            sys.stdout = saved_stdout

        return {
            "content": [{"type": "text", "text": json.dumps(report, ensure_ascii=False, indent=2)}],
        }
    except Exception as e:
        # Ensure stdout is restored even on exception
        if sys.stdout != sys.__stdout__ and hasattr(sys.stdout, 'name') and sys.stdout.name == os.devnull:
            sys.stdout.close()
            sys.stdout = sys.__stdout__
        logger.error(f"Health check failed: {e}", exc_info=True)
        return {
            "content": [{"type": "text", "text": f"Health check error: {e}"}],
            "isError": True,
        }


def _exec_data_freshness(args: Dict) -> Dict:
    """Check data freshness by reading file modification times."""
    threshold = args.get("threshold_days", 0)
    now = time.time()
    results = []

    if not os.path.exists(WASHED_DIR):
        return {
            "content": [{"type": "text", "text": f"WASHED_DATA directory not found: {WASHED_DIR}"}],
            "isError": True,
        }

    for fname in sorted(os.listdir(WASHED_DIR)):
        if not fname.startswith("002_") or not fname.endswith(".csv"):
            continue
        country = fname.replace("002_", "").replace(".csv", "")
        if not _COUNTRY_CODE_RE.match(country):
            continue
        fpath = os.path.join(WASHED_DIR, fname)
        mtime = os.path.getmtime(fpath)
        days_old = (now - mtime) / 86400
        size_mb = os.path.getsize(fpath) / (1024 * 1024)

        if threshold > 0 and days_old < threshold:
            continue

        results.append({
            "country": country,
            "days_since_update": round(days_old, 1),
            "last_modified": datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"),
            "size_mb": round(size_mb, 2),
            "stale": days_old > 30,
        })

    # Sort: most stale first
    results.sort(key=lambda x: x["days_since_update"], reverse=True)

    summary = {
        "total_countries": len(results),
        "stale_count": sum(1 for r in results if r["stale"]),
        "freshest": results[-1]["country"] if results else None,
        "stalest": results[0]["country"] if results else None,
        "countries": results,
    }

    return {
        "content": [{"type": "text", "text": json.dumps(summary, ensure_ascii=False, indent=2)}],
    }


def _exec_run_country_etl(args: Dict) -> Dict:
    """Execute ETL for a specific country via dispatcher.py."""
    country = args.get("country", "")
    if not country:
        return {
            "content": [{"type": "text", "text": "Error: 'country' parameter is required"}],
            "isError": True,
        }

    dispatcher_path = os.path.join(ETL_DIR, "dispatcher.py")
    if not os.path.exists(dispatcher_path):
        return {
            "content": [{"type": "text", "text": f"Dispatcher not found: {dispatcher_path}"}],
            "isError": True,
        }

    # Determine python executable (prefer venv if available)
    venv_python = os.path.join(BOT_DIR, ".venv", "bin", "python3")
    python_cmd = venv_python if os.path.exists(venv_python) else sys.executable

    logger.info(f"Running ETL for country={country} using {python_cmd}")

    try:
        result = subprocess.run(
            [python_cmd, dispatcher_path, "--country", country],
            capture_output=True,
            text=True,
            timeout=600,  # 10-minute timeout
            cwd=BOT_DIR,
        )

        output = {
            "country": country,
            "exit_code": result.returncode,
            "success": result.returncode == 0,
            "stdout": result.stdout[-3000:] if result.stdout else "",
            "stderr": result.stderr[-1000:] if result.stderr else "",
        }

        return {
            "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False, indent=2)}],
            "isError": result.returncode != 0,
        }
    except subprocess.TimeoutExpired:
        return {
            "content": [{"type": "text", "text": f"ETL for {country} timed out after 600s"}],
            "isError": True,
        }
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"ETL execution error: {e}"}],
            "isError": True,
        }


def _exec_run_full_update(args: Dict) -> Dict:
    """Execute the full update script."""
    dry_run = args.get("dry_run", False)
    script_path = os.path.join(BOT_DIR, "scheduled", "run_all_updates.sh")

    if not os.path.exists(script_path):
        return {
            "content": [{"type": "text", "text": f"Update script not found: {script_path}"}],
            "isError": True,
        }

    if dry_run:
        return {
            "content": [{"type": "text", "text": json.dumps({
                "mode": "dry_run",
                "script": script_path,
                "message": "Would execute full pipeline update for all 10 countries. "
                           "Estimated time: 10-30 minutes.",
            }, ensure_ascii=False, indent=2)}],
        }

    logger.info("Running full pipeline update...")

    try:
        result = subprocess.run(
            ["bash", script_path],
            capture_output=True,
            text=True,
            timeout=1800,  # 30-minute timeout
            cwd=BOT_DIR,
        )

        output = {
            "exit_code": result.returncode,
            "success": result.returncode == 0,
            "stdout_tail": result.stdout[-5000:] if result.stdout else "",
            "stderr_tail": result.stderr[-2000:] if result.stderr else "",
        }

        return {
            "content": [{"type": "text", "text": json.dumps(output, ensure_ascii=False, indent=2)}],
            "isError": result.returncode != 0,
        }
    except subprocess.TimeoutExpired:
        return {
            "content": [{"type": "text", "text": "Full update timed out after 1800s"}],
            "isError": True,
        }
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Full update error: {e}"}],
            "isError": True,
        }


def _exec_list_raw_files(args: Dict) -> Dict:
    """List raw data files for a country."""
    country = args.get("country", "")
    if not country:
        return {
            "content": [{"type": "text", "text": "Error: 'country' parameter is required"}],
            "isError": True,
        }

    country_dir = os.path.join(RAW_DIR, country)
    if not os.path.exists(country_dir):
        return {
            "content": [{"type": "text", "text": f"Directory not found: RAW_DATA/{country}/"}],
            "isError": True,
        }

    files = []
    for item in sorted(os.listdir(country_dir)):
        # 跳过 macOS 元数据文件（.DS_Store, ._AppleDouble 资源叉等）
        if item == ".DS_Store" or item.startswith("._"):
            continue
        item_path = os.path.join(country_dir, item)
        if os.path.isfile(item_path):
            stat = os.stat(item_path)
            files.append({
                "name": item,
                "size_mb": round(stat.st_size / (1024 * 1024), 2),
                "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
            })
        elif os.path.isdir(item_path):
            # Count files in subdirectory
            sub_count = len([f for f in os.listdir(item_path) if not f.startswith(".")])
            files.append({
                "name": item + "/",
                "type": "directory",
                "file_count": sub_count,
            })

    result = {
        "country": country,
        "path": f"RAW_DATA/{country}/",
        "total_items": len(files),
        "files": files,
    }

    return {
        "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
    }


def _exec_read_etl_log(args: Dict) -> Dict:
    """Read ETL dispatch log."""
    last_n = args.get("last_n", 20)

    log_path = os.path.join(RAW_DIR, "etl_dispatch_log.json")
    if not os.path.exists(log_path):
        return {
            "content": [{"type": "text", "text": "No ETL dispatch log found. Pipeline may not have been run yet."}],
        }

    try:
        with open(log_path, "r", encoding="utf-8") as f:
            log_data = json.load(f)

        if isinstance(log_data, list):
            entries = log_data[-last_n:]
        else:
            entries = [log_data]

        result = {
            "total_entries": len(log_data) if isinstance(log_data, list) else 1,
            "showing": len(entries),
            "entries": entries,
        }

        return {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
        }
    except Exception as e:
        return {
            "content": [{"type": "text", "text": f"Error reading ETL log: {e}"}],
            "isError": True,
        }


# Tool dispatch table
TOOL_DISPATCH = {
    "pipeline_health_check": _exec_health_check,
    "data_freshness": _exec_data_freshness,
    "run_country_etl": _exec_run_country_etl,
    "run_full_update": _exec_run_full_update,
    "list_raw_files": _exec_list_raw_files,
    "read_etl_log": _exec_read_etl_log,
}


# ---------------------------------------------------------------------------
#  MCP Server
# ---------------------------------------------------------------------------

class BOT001MCPServer:
    """
    MCP server for BOT001 pipeline tools.

    Lifecycle (stdio transport):
        Client → initialize
        Server ← server info + capabilities
        Client → initialized (notification)
        Client → tools/list
        Server ← 6 tool definitions
        Client → tools/call
        Server ← tool result
    """

    def __init__(self):
        self._initialized = False
        self._handlers = {
            "initialize": self._handle_initialize,
            "initialized": self._handle_initialized,
            "ping": self._handle_ping,
            "tools/list": self._handle_tools_list,
            "tools/call": self._handle_tools_call,
            "resources/list": self._handle_resources_list,
            "resources/read": self._handle_resources_read,
            "prompts/list": self._handle_prompts_list,
        }

    # ------------------------------------------------------------------
    #  Transport: stdio
    # ------------------------------------------------------------------

    def run_stdio(self) -> None:
        """Main loop: read JSON-RPC from stdin, write to stdout."""
        logger.info(f"BOT001 MCP Server starting (stdio transport, BOT_DIR={BOT_DIR})")

        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue

            try:
                request = json.loads(line)
            except json.JSONDecodeError as e:
                self._write_response(self._error_response(
                    None, PARSE_ERROR, f"Parse error: {e}"
                ))
                continue

            response = self._dispatch(request)
            if response is not None:
                self._write_response(response)

        logger.info("MCP Server: stdin closed, shutting down.")

    def _write_response(self, response: Dict[str, Any]) -> None:
        """Write a JSON-RPC response to stdout."""
        out = json.dumps(response, ensure_ascii=False)
        sys.stdout.write(out + "\n")
        sys.stdout.flush()

    # ------------------------------------------------------------------
    #  Dispatch
    # ------------------------------------------------------------------

    def _dispatch(self, request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Route a JSON-RPC request to the appropriate handler."""
        method = request.get("method", "")
        params = request.get("params", {})
        req_id = request.get("id")  # None for notifications

        handler = self._handlers.get(method)
        if handler is None:
            if req_id is not None:
                return self._error_response(req_id, METHOD_NOT_FOUND, f"Unknown method: {method}")
            return None

        try:
            result = handler(params)
            if req_id is not None:
                return {"jsonrpc": "2.0", "id": req_id, "result": result}
            return None  # Notifications don't get responses
        except Exception as e:
            logger.error(f"Handler error for {method}: {e}", exc_info=True)
            if req_id is not None:
                return self._error_response(req_id, INTERNAL_ERROR, str(e))
            return None

    @staticmethod
    def _error_response(req_id, code: int, message: str) -> Dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }

    # ------------------------------------------------------------------
    #  MCP Handlers
    # ------------------------------------------------------------------

    def _handle_initialize(self, params: Dict) -> Dict:
        """MCP initialize handshake."""
        client_info = params.get("clientInfo", {})
        logger.info(
            f"MCP initialize from {client_info.get('name', 'unknown')} "
            f"v{client_info.get('version', '?')}"
        )
        return {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {
                "tools": {},
                "resources": {},
            },
            "serverInfo": {
                "name": "BOT001-Pipeline",
                "version": "1.0.0",
            },
        }

    def _handle_initialized(self, params: Dict) -> None:
        """MCP initialized notification."""
        self._initialized = True
        logger.info("MCP session initialized successfully")
        return None

    def _handle_ping(self, params: Dict) -> Dict:
        return {}

    def _handle_tools_list(self, params: Dict) -> Dict:
        """Return all 6 tool definitions."""
        return {"tools": TOOL_DEFINITIONS}

    def _handle_tools_call(self, params: Dict) -> Dict:
        """Execute a tool and return the result."""
        tool_name = params.get("name", "")
        arguments = params.get("arguments", {})

        if not tool_name:
            return {
                "content": [{"type": "text", "text": "Error: missing 'name'"}],
                "isError": True,
            }

        handler = TOOL_DISPATCH.get(tool_name)
        if handler is None:
            return {
                "content": [{"type": "text", "text": f"Unknown tool: {tool_name}"}],
                "isError": True,
            }

        logger.info(f"tools/call: {tool_name}({json.dumps(arguments, ensure_ascii=False)[:200]})")

        try:
            return handler(arguments)
        except Exception as e:
            logger.error(f"Tool execution failed: {e}", exc_info=True)
            return {
                "content": [{"type": "text", "text": f"Execution error: {e}"}],
                "isError": True,
            }

    def _handle_resources_list(self, params: Dict) -> Dict:
        """List available data resources."""
        resources = []

        # WASHED_DATA CSVs
        if os.path.exists(WASHED_DIR):
            for fname in sorted(os.listdir(WASHED_DIR)):
                if fname.startswith("002_") and fname.endswith(".csv"):
                    country = fname.replace("002_", "").replace(".csv", "")
                    if not _COUNTRY_CODE_RE.match(country):
                        continue
                    fpath = os.path.join(WASHED_DIR, fname)
                    size_mb = round(os.path.getsize(fpath) / (1024 * 1024), 2)
                    resources.append({
                        "uri": f"bot001://washed/{country}",
                        "name": fname,
                        "description": f"Cleaned ETL output for {country} ({size_mb} MB)",
                        "mimeType": "text/csv",
                    })

        # RAW_DATA directories
        if os.path.exists(RAW_DIR):
            for dirname in sorted(os.listdir(RAW_DIR)):
                dirpath = os.path.join(RAW_DIR, dirname)
                if os.path.isdir(dirpath) and not dirname.startswith("."):
                    count = len([f for f in os.listdir(dirpath) if not f.startswith(".")])
                    resources.append({
                        "uri": f"bot001://raw/{dirname}",
                        "name": f"RAW_DATA/{dirname}/",
                        "description": f"Raw data directory for {dirname} ({count} files)",
                        "mimeType": "application/octet-stream",
                    })

        return {"resources": resources}

    def _handle_resources_read(self, params: Dict) -> Dict:
        """Read a specific resource."""
        uri = params.get("uri", "")

        if uri.startswith("bot001://washed/"):
            country = uri.replace("bot001://washed/", "")
            fpath = os.path.join(WASHED_DIR, f"002_{country}.csv")
            if not os.path.exists(fpath):
                return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": f"File not found: {fpath}"}]}

            # Read first 100 lines (header + sample data) to avoid overwhelming context
            try:
                with open(fpath, "r", encoding="utf-8-sig") as f:
                    lines = [f.readline() for _ in range(100)]
                text = "".join(lines)
                total_lines = sum(1 for _ in open(fpath, encoding="utf-8-sig"))
                text += f"\n\n[Showing first 100 of {total_lines} lines]"
                return {"contents": [{"uri": uri, "mimeType": "text/csv", "text": text}]}
            except Exception as e:
                return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": f"Read error: {e}"}]}

        return {"contents": [{"uri": uri, "mimeType": "text/plain", "text": f"Unknown resource: {uri}"}]}

    def _handle_prompts_list(self, params: Dict) -> Dict:
        """No prompts — return empty."""
        return {"prompts": []}


# ---------------------------------------------------------------------------
#  Entry Point
# ---------------------------------------------------------------------------

def main():
    server = BOT001MCPServer()
    server.run_stdio()


if __name__ == "__main__":
    main()
