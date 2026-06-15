# Boot convention — read first

**"Start BOT003" / "拉起 BOT003 前后端" / "重启 BOT003" means launch all 4 services**, not just the BOT003 pair. The web shell at :5173 fan-outs to BOT050 and BOT100 on first paint; booting only Flask + Vite leaves embedded panels empty with 502s in the browser console.

| Service | Port | Cwd | Venv | Command |
|---|---|---|---|---|
| BOT003 Flask | 5001 | `BOT003` | `.venv` (3.14) | `python -m bot003.dashboard.app` |
| BOT003 Vite | 5173 | `BOT003/web` | — | `npm run dev` |
| BOT050 FastAPI | 8050 | `BOT003/backend/bot050` | `.venv` (3.11) | `uvicorn bot050.api.main:create_app --factory --host 127.0.0.1 --port 8050` |
| BOT100 chat server | 8100 | `BOT003/backend/bot100` | `venv` (3.11) | `BOT100_HOME=$PWD PYTHONPATH=$PWD/src uvicorn bot100.server.chat_server:app --host 127.0.0.1 --port 8100` |

Pre-flight: `lsof -nP -iTCP:5001,5173,8050,8100 -sTCP:LISTEN` to detect partial-restart leftovers. Health endpoints: `/api/health` (BOT003), `/` (Vite, via `localhost` not `127.0.0.1` because Vite binds IPv6), `/api/health` (BOT050), `/api/bot100/health` (BOT100). Full doc: `README.md` § Quick start.

Only narrow scope when the caller explicitly says so ("only Flask", "前端", etc.). Don't ask "should I start BOT050 too?" — the answer is yes by default.

For development setup, the test matrix, and commit/PR conventions, see
[CONTRIBUTING.md](CONTRIBUTING.md).
