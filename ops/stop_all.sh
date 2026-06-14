#!/usr/bin/env bash
set -euo pipefail

OPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$OPS_DIR/.." && pwd)"
MANIFEST="$OPS_DIR/service_manifest.json"

python3 - "$MANIFEST" "$ROOT" <<'PY'
import json
import subprocess
import sys
import time
from pathlib import Path

manifest_path = Path(sys.argv[1])
_root = Path(sys.argv[2])
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))


def screen_exists(session: str) -> bool:
    result = subprocess.run(["screen", "-list"], text=True, capture_output=True, check=False)
    return f".{session}" in result.stdout or f"\t{session}" in result.stdout


for service in manifest["services"]:
    session = service["screen_session"]
    sessions = [session, *service.get("screen_aliases", [])]
    stopped = False
    for candidate in sessions:
        if screen_exists(candidate):
            subprocess.run(["screen", "-S", candidate, "-X", "quit"], check=False)
            print(f"STOPPED {service['id']} screen:{candidate}")
            stopped = True
            time.sleep(0.2)
    if not stopped:
        print(f"SKIPPED {service['id']} no screen session {session}")
PY
