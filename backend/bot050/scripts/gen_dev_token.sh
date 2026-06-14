#!/usr/bin/env bash
# Generate a 32-byte hex bearer token and (optionally) write it to a local .env
# file as BOT050_API_TOKEN / BOT050_JWT_SECRET. Idempotent; refuses to clobber
# an existing token unless --force is given.
#
# Usage:
#   ./scripts/gen_dev_token.sh                  # print a fresh token to stdout
#   ./scripts/gen_dev_token.sh --write          # set BOT050_API_TOKEN in .env
#   ./scripts/gen_dev_token.sh --write --jwt    # set BOT050_JWT_SECRET in .env
#   ./scripts/gen_dev_token.sh --write --force  # overwrite an existing value
#
# Why a script (T3.3): the previous baseline left BOT050 wide open on
# 127.0.0.1; operators had no canonical command for "give me a strong token,
# right format, right key name". This commits that step to muscle memory.

set -euo pipefail

# Resolve the script-relative .env path so it works from any cwd.
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$HERE/.env"
ENV_EXAMPLE="$HERE/.env.example"

WRITE=0
FORCE=0
KIND="api"  # api | jwt

while [[ $# -gt 0 ]]; do
  case "$1" in
    --write) WRITE=1; shift ;;
    --force) FORCE=1; shift ;;
    --jwt)   KIND="jwt"; shift ;;
    --api)   KIND="api"; shift ;;
    -h|--help)
      sed -n '2,18p' "$0"
      exit 0
      ;;
    *)
      echo "unknown option: $1" >&2
      exit 2
      ;;
  esac
done

# Prefer openssl (always present on macOS / typical Linux dev box).
# Fall back to /dev/urandom for the rare environment without openssl.
if command -v openssl >/dev/null 2>&1; then
  TOKEN="$(openssl rand -hex 32)"
else
  TOKEN="$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
fi

case "$KIND" in
  api) ENV_KEY="BOT050_API_TOKEN" ;;
  jwt) ENV_KEY="BOT050_JWT_SECRET" ;;
esac

if [[ "$WRITE" -eq 0 ]]; then
  echo "# Copy into backend/bot050/.env (or pipe with --write):"
  echo "$ENV_KEY=$TOKEN"
  exit 0
fi

# --write path: bootstrap .env from .env.example if missing.
if [[ ! -f "$ENV_FILE" ]]; then
  if [[ -f "$ENV_EXAMPLE" ]]; then
    cp "$ENV_EXAMPLE" "$ENV_FILE"
    echo "Created $ENV_FILE from .env.example."
  else
    : > "$ENV_FILE"
    echo "Created empty $ENV_FILE (no .env.example to seed from)."
  fi
fi

# Detect an existing non-empty value for this key.
EXISTING="$(grep -E "^${ENV_KEY}=[^[:space:]]+" "$ENV_FILE" || true)"

if [[ -n "$EXISTING" ]] && [[ "$FORCE" -eq 0 ]]; then
  echo "Refusing to overwrite existing ${ENV_KEY} in $ENV_FILE."
  echo "  Re-run with --force to rotate."
  echo "  Current value masked: ${EXISTING%%=*}=$(printf '%s' "${EXISTING#*=}" | sed 's/./*/g' | cut -c1-32)…"
  exit 1
fi

# Comment-out the old uncommented entry (preserves the line for diff context)
# then append the new one. Avoids deleting any inline comments adjacent to the
# old value.
TMP="$(mktemp)"
trap 'rm -f "$TMP"' EXIT
awk -v key="$ENV_KEY" '
  $0 ~ "^" key "=" {print "# (rotated " strftime("%Y-%m-%dT%H:%M:%S%z") ") " $0; next}
  {print}
' "$ENV_FILE" > "$TMP"
mv "$TMP" "$ENV_FILE"
echo "${ENV_KEY}=${TOKEN}" >> "$ENV_FILE"

# Chmod-tighten — .env files commonly have world-readable bits from cp.
chmod 600 "$ENV_FILE"

echo "Wrote a fresh ${ENV_KEY} to $ENV_FILE (chmod 600)."
echo "Restart uvicorn on :8050 to pick it up."
