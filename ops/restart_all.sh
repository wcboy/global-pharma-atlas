#!/usr/bin/env bash
set -euo pipefail

OPS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$OPS_DIR/.." && pwd)"
MANIFEST="$OPS_DIR/service_manifest.json"

"$OPS_DIR/stop_all.sh"
sleep 1
"$OPS_DIR/start_all.sh"
"$OPS_DIR/health_check.sh" --wait 60
