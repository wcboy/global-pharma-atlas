#!/usr/bin/env bash
set -euo pipefail

OPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$OPS_DIR/.." && pwd)"
MANIFEST="$OPS_DIR/service_manifest.json"

python3 - "$MANIFEST" "$ROOT" <<'PY'
import json
import shutil
import subprocess
import sys
from pathlib import Path

manifest_path = Path(sys.argv[1])
root = Path(sys.argv[2])
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

failures = []
warnings = []


def ok(message: str) -> None:
    print(f"OK   {message}")


def fail(message: str) -> None:
    failures.append(message)
    print(f"FAIL {message}")


def warn(message: str) -> None:
    warnings.append(message)
    print(f"WARN {message}")


for binary in ("python3", "screen", "lsof"):
    if shutil.which(binary):
        ok(f"{binary} available")
    else:
        fail(f"{binary} is missing")

if shutil.which("npm"):
    ok("npm available")
else:
    warn("npm is missing; BOT003 Vite cannot start until Node dependencies are installed")

warehouse = root / "data" / "04_warehouse" / "master_database_v3.duckdb"
if warehouse.exists():
    ok(f"warehouse found: {warehouse.relative_to(root)}")
else:
    fail(f"warehouse missing: {warehouse}")

if (root / ".env.example").exists():
    ok(".env.example present")
else:
    fail(".env.example missing")

for service in manifest["services"]:
    cwd = root / service["cwd"]
    if cwd.exists():
        ok(f"{service['id']} cwd present: {service['cwd']}")
    else:
        fail(f"{service['id']} cwd missing: {cwd}")

    venv = service.get("venv")
    if venv:
        activate = cwd / venv / "bin" / "activate"
        if activate.exists():
            ok(f"{service['id']} venv present: {service['cwd']}/{venv}")
        else:
            fail(f"{service['id']} venv missing: {activate}")

    port = int(service["port"])
    result = subprocess.run(
        ["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"],
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode == 0:
        warn(f"{service['id']} port {port} is already listening")
    else:
        ok(f"{service['id']} port {port} is free")

node_modules = root / "web" / "node_modules"
if node_modules.exists():
    ok("web/node_modules present")
else:
    warn("web/node_modules missing; run npm install in web before starting Vite")

print(f"SUMMARY failures={len(failures)} warnings={len(warnings)}")
raise SystemExit(1 if failures else 0)
PY
