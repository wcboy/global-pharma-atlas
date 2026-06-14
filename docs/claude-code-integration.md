# Claude Code Integration

BOT003's MCP server runs as a subprocess spawned by Claude Code. Wire it up once, restart Claude Code, and the 19 tools become available under the `bot003-pharma-viz` namespace.

## MCP config

Add to `~/.claude.json` (or the equivalent workspace `.mcp.json`):

```json
{
  "mcpServers": {
    "bot003-pharma-viz": {
      "command": "<repo-root>/.venv/bin/python",
      "args": ["-m", "bot003.mcp.server"],
      "cwd": "<repo-root>",
      "env": {
        "BOT002_DB_PATH": "data/04_warehouse/master_database_v3.duckdb"
      }
    }
  }
}
```

Notes:

- The `command` must point at the exact Python interpreter where `bot003` is installed (`pip install -e .` from the project root). On this workstation that's `<BOT003>/.venv/bin/python`, which is a symlink into `~/local-venvs/bot003` (see `deployment.md` for the external-volume reason).
- Paths contain spaces — keep them quoted in the JSON (no escape needed; JSON-level quoting is enough).
- `cwd` matters: `config.py` resolves default paths relative to the project root (e.g. the default BOT002 DB path `../BOT002/...`, the default `output/` and `logs/` directories). Point it at the BOT003 root.
- The `env` block overrides specific variables without touching your user environment. Add `BOT003_OUTPUT_DIR`, `BOT003_LOG_DIR`, `BOT003_FX_CSV`, `BOT003_PPP_CSV` etc. here if your layout differs from the defaults.
- `.env` in the project root is also loaded (via `python-dotenv`), but the MCP-level `env` takes precedence.

## Restart + verify

Fully quit and relaunch Claude Code after editing the config; MCP servers are only spawned at startup.

Inside a Claude Code session, list registered MCP servers and their tools:

```
/mcp list
```

Expected output includes `bot003-pharma-viz` with **19 tools**:

```
query_bot002_db, list_drugs, get_pricing_panel,
generate_its_chart, generate_did_chart, generate_forest_plot,
generate_sankey, generate_radar_chart, generate_funnel_chart,
generate_waterfall, generate_lorenz_curve,
generate_china_map, generate_world_map,
generate_animated_chart, generate_bar_race,
analyze_csv, pivot_table, statistical_test,
generate_dashboard
```

A quick smoke test from Claude Code:

```
Use query_bot002_db to count rows in Fact_Pricing.
```

Expected response body (values reflect the warehouse at smoke time):

```json
{"rows": [{"count_star()": 10062769}], "row_count": 1, "truncated": false}
```

## Troubleshooting

### `/mcp list` doesn't show `bot003-pharma-viz`

1. Confirm `~/.claude.json` is valid JSON (Claude Code silently ignores malformed configs).
2. Confirm the `command` path exists and is executable: `ls -l "<BOT003>/.venv/bin/python"`.
3. Confirm the package is installed into that interpreter: `<BOT003>/.venv/bin/python -c "import bot003; print(bot003.__version__)"` should print `2.0.0`.
4. Quit Claude Code fully (menu bar / task manager — the CLI's `/quit` is not enough) and relaunch.

### Server spawns but returns 0 tools, or every `tools/call` errors

Tail the log written by the MCP process:

```bash
tail -f "<repo-root>/logs/mcp_server.log"
```

What to look for:

- `BOT002 DB not found at <path>` — the DuckDB warehouse isn't where `BOT002_DB_PATH` says it is. Fix the `env` block in the MCP config or the `.env` file.
- `Unsafe filename: …` or `data_path outside search dirs: …` — a tool call passed a path outside `SETTINGS.output_dir` / `tests/fixtures`. Either move the file or add the directory to `data_search_dirs` (edit in `config.py`).
- `UnsafeSqlError: …` — `query_bot002_db` received SQL that failed the SELECT/CTE-only gate. See `mcp-tools.md` for the exact rules.
- `Handler crash` with a traceback — an unexpected error in a tool handler. File a bug with the traceback.

### Banner noise pollutes the RPC channel

The server writes its banner (`=== bot003-pharma-viz v2.0.0 ===`, DB path, tool list) to **stderr** on purpose so stdout stays pure JSON-RPC. If you see banner text in a client that claims the server is misbehaving, confirm the client is reading stdout and stderr on separate file descriptors — Claude Code does this correctly.
