#!/usr/bin/env bash
set -euo pipefail

OPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$OPS_DIR/.." && pwd)"
MANIFEST="${BOT003_OPS_MANIFEST:-$OPS_DIR/service_manifest.json}"

python3 - "$MANIFEST" "$ROOT" "$@" <<'PY'
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

manifest_path = Path(sys.argv[1])
_root = Path(sys.argv[2])
args = sys.argv[3:]
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

wait_seconds = 0
if args:
    if len(args) == 2 and args[0] == "--wait":
        wait_seconds = int(args[1])
    else:
        raise SystemExit("usage: ops/health_check.sh [--wait SECONDS]")


def check(service: dict) -> tuple[bool, str]:
    health = service["health"]
    request = urllib.request.Request(health["url"], method=health["method"])
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            status = response.status
            required_text = health.get("contains")
            body = ""
            if required_text:
                body = response.read(4096).decode("utf-8", errors="replace")
    except (OSError, TimeoutError, urllib.error.URLError) as exc:
        return False, f"{service['id']} ERROR {health['url']} {exc}"

    expected_status = int(health.get("expect_status", 200))
    if status != expected_status:
        return False, f"{service['id']} FAIL status={status} expected={expected_status}"
    if required_text and required_text.lower() not in body.lower():
        return False, f"{service['id']} FAIL missing text {required_text!r}"
    return True, f"{service['id']} OK {health['url']}"


deadline = time.monotonic() + wait_seconds
last_messages: list[str] = []
while True:
    results = [check(service) for service in manifest["services"]]
    last_messages = [message for _ok, message in results]
    if all(ok for ok, _message in results):
        for message in last_messages:
            print(message)
        raise SystemExit(0)
    if wait_seconds <= 0 or time.monotonic() >= deadline:
        for message in last_messages:
            print(message)
        raise SystemExit(1)
    time.sleep(2)
PY
