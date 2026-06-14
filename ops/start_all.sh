#!/usr/bin/env bash
set -euo pipefail

OPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$OPS_DIR/.." && pwd)"
MANIFEST="$OPS_DIR/service_manifest.json"

python3 - "$MANIFEST" "$ROOT" <<'PY'
import json
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

manifest_path = Path(sys.argv[1])
root = Path(sys.argv[2])
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

if shutil.which("screen") is None:
    raise SystemExit("ERROR: screen is required for long-running BOT003 services.")


def screen_exists(session: str) -> bool:
    result = subprocess.run(["screen", "-list"], text=True, capture_output=True, check=False)
    return f".{session}" in result.stdout or f"\t{session}" in result.stdout


def port_listening(port: int) -> bool:
    result = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"],
        text=True,
        capture_output=True,
        check=False,
    )
    return result.returncode == 0 and str(port) in result.stdout


started = []
skipped = []
for service in manifest["services"]:
    session = service["screen_session"]
    sessions = [session, *service.get("screen_aliases", [])]
    port = int(service["port"])
    cwd = root / service["cwd"]
    command = service["command"]

    running_session = next((name for name in sessions if screen_exists(name)), None)
    if running_session:
        skipped.append(f"{service['id']} already has screen session {running_session}")
        continue
    if port_listening(port):
        skipped.append(f"{service['id']} skipped: port {port} is already listening")
        continue
    if not cwd.exists():
        raise SystemExit(f"ERROR: {service['id']} cwd does not exist: {cwd}")

    launch = f"cd {shlex.quote(str(cwd))} && {command}"
    subprocess.run(["screen", "-dmS", session, "bash", "-lc", launch], check=True)
    started.append(f"{service['id']} -> screen:{session} port:{port}")
    time.sleep(0.4)

for line in started:
    print(f"STARTED {line}")
for line in skipped:
    print(f"SKIPPED {line}")
print("Run ops/health_check.sh --wait 60 to verify readiness.")
PY
