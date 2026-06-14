#!/usr/bin/env bash
# Generate a 32-byte hex bearer token and (optionally) write it to .env as
# BOT100_API_TOKEN. The token slot is reserved for the BOT100 chat server's
# future write-gate (mirrors bot050's BOT050_API_TOKEN). Setting it today is
# a no-op at runtime, but lets operators pre-stage credentials before the
# enforcement code lands.
#
# Usage:
#   ./scripts/gen_dev_token.sh                  # print a fresh token to stdout
#   ./scripts/gen_dev_token.sh --write          # set BOT100_API_TOKEN in .env
#   ./scripts/gen_dev_token.sh --write --force  # rotate
#
# See bot050/scripts/gen_dev_token.sh for the canonical implementation;
# kept in sync intentionally so the two services have identical UX.

set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$HERE/.env"
ENV_EXAMPLE="$HERE/.env.example"

WRITE=0
FORCE=0
KIND="api"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --write) WRITE=1; shift ;;
    --force) FORCE=1; shift ;;
    --api)   KIND="api"; shift ;;
    -h|--help)
      sed -n '2,15p' "$0"
      exit 0
      ;;
    *)
      echo "unknown option: $1" >&2
      exit 2
      ;;
  esac
done

if command -v openssl >/dev/null 2>&1; then
  TOKEN="$(openssl rand -hex 32)"
else
  TOKEN="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
fi

ENV_KEY="BOT100_API_TOKEN"

if [[ "$WRITE" -eq 0 ]]; then
  echo "# Copy into backend/bot100/.env (or pipe with --write):"
  echo "$ENV_KEY=$TOKEN"
  exit 0
fi

if [[ ! -f "$ENV_FILE" ]]; then
  if [[ -f "$ENV_EXAMPLE" ]]; then
    cp "$ENV_EXAMPLE" "$ENV_FILE"
    echo "Created $ENV_FILE from .env.example."
  else
    : > "$ENV_FILE"
    echo "Created empty $ENV_FILE (no .env.example to seed from)."
  fi
fi

EXISTING="$(grep -E "^${ENV_KEY}=[^[:space:]]+" "$ENV_FILE" || true)"

if [[ -n "$EXISTING" ]] && [[ "$FORCE" -eq 0 ]]; then
  echo "Refusing to overwrite existing ${ENV_KEY} in $ENV_FILE."
  echo "  Re-run with --force to rotate."
  exit 1
fi

TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
awk -v key="$ENV_KEY" '
  $0 ~ "^" key "=" {print "# (rotated " strftime("%Y-%m-%dT%H:%M:%S%z") ") " $0; next}
  {print}
' "$ENV_FILE" > "$TMP"
mv "$TMP" "$ENV_FILE"
echo "${ENV_KEY}=${TOKEN}" >> "$ENV_FILE"
chmod 600 "$ENV_FILE"

echo "Wrote a fresh ${ENV_KEY} to $ENV_FILE (chmod 600)."
echo "Restart uvicorn on :8100 once the chat-server auth gate is enabled."
