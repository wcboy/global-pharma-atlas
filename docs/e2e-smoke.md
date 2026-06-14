# E2E Smoke Test

Run this after changing deployment scripts, frontend integration, BOT050 policy
graph behavior, or BOT100 chat/tool behavior.

## 1. Preflight

```bash
cd "<repo-root>"
ops/doctor.sh
```

`doctor.sh` must report zero failures. Warnings about already-listening ports are
acceptable only when you intentionally have the stack running.

## 2. Start Or Restart The Stack

```bash
ops/restart_all.sh
```

This stops the four known `screen` sessions, starts them again from
`ops/service_manifest.json`, then waits for health checks.

If you only want to verify an already-running stack:

```bash
ops/health_check.sh --wait 60
```

Expected health targets:

- BOT003 Flask: `http://127.0.0.1:5001/api/health`
- BOT003 Vite: `http://127.0.0.1:5173/`
- BOT050 API: `http://127.0.0.1:8050/api/health`
- BOT100 API: `http://127.0.0.1:8100/api/bot100/health`

## 3. Browser Smoke

Open `http://localhost:5173`.

Verify:

- [ ] The main web shell loads without a blank screen.
- [ ] A drug-price dashboard/comparator view can fetch BOT003 data.
- [ ] BOT050 Policy Graph scene list loads.
- [ ] A BOT050 scene can be opened without canvas crash.
- [ ] BOT100 Agents panel reaches `/api/bot100/health`.
- [ ] BOT100 providers/tools surfaces render instead of showing a connection error.
- [ ] Switching between dashboard, Policy Graph, and Agent panels does not require a page reload.

## 4. Command Checks

```bash
pytest tests/unit/test_ops_deployment.py -q
bash -n ops/*.sh
```

Run broader checks when the touched area warrants it:

```bash
pytest tests/ -v

cd web
npm run typecheck
npm run test
npm run build
```

## Known Notes

- Browser access uses `http://localhost:5173`, while ops health uses
  `http://127.0.0.1:5173/` to avoid Python resolving `localhost` to an
  unavailable IPv6 listener.
- Ports 5001, 5173, 8050, and 8100 are part of the local contract. Avoid
  silently moving services to alternate ports; the web shell and service configs
  assume these defaults.
- `ops/start_all.sh` skips a service when its port is already occupied. Use
  `lsof -nP -iTCP:5001,5173,8050,8100 -sTCP:LISTEN` to identify stale listeners.
