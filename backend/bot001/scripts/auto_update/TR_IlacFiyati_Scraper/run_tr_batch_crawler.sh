#!/usr/bin/env bash
# Batch detail crawler with adaptive cooldown.
# Each batch: scraper.py --max-details $BATCH_SIZE --cf-abort-threshold 3.
# After batch: cooldown $COOLDOWN_OK normally, $COOLDOWN_CF if CF abort hit.
# Stops when scraper logs "Nothing to crawl" or two consecutive 0-row batches.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

BOT_ROOT="$(cd "$ROOT/../../.." && pwd)"
SLUGS="${SLUGS:-$BOT_ROOT/data/RAW_DATA/TR/001_TR_ilacfiyati_slugs_20260430.txt}"
CSV="${CSV:-$BOT_ROOT/data/RAW_DATA/TR/001_TR_ilacfiyati_raw_20260430.csv}"
BATCH_SIZE="${BATCH_SIZE:-80}"
COOLDOWN_OK="${COOLDOWN_OK:-1800}"   # 30 min when no CF
COOLDOWN_CF="${COOLDOWN_CF:-2700}"   # 45 min when CF abort
DETAIL_MIN="${DETAIL_MIN:-5}"
DETAIL_MAX="${DETAIL_MAX:-12}"
MAX_BATCHES="${MAX_BATCHES:-100}"

LOG_DIR="$ROOT/logs"
mkdir -p "$LOG_DIR"
SESSION_LOG="$LOG_DIR/batch_session_$(date +%Y%m%d_%H%M%S).log"
echo "$SESSION_LOG" >"$LOG_DIR/latest_session_log.txt"
echo "$CSV" >"$LOG_DIR/latest_session_out.txt"

VENV="$ROOT/.venv"
export PLAYWRIGHT_CDP_ENDPOINT="${PLAYWRIGHT_CDP_ENDPOINT:-http://localhost:9222}"
export HEADLESS="${HEADLESS:-0}"

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" | tee -a "$SESSION_LOG"; }

count_rows() {
  if [ -f "$CSV" ]; then
    n=$(wc -l <"$CSV")
    echo $((n - 1))
  else
    echo 0
  fi
}

log "=== TR batch detail crawler ==="
log "SLUGS=$SLUGS"
log "CSV=$CSV"
log "BATCH_SIZE=$BATCH_SIZE  COOLDOWN_OK=${COOLDOWN_OK}s  COOLDOWN_CF=${COOLDOWN_CF}s"
log "DETAIL_DELAY=uniform($DETAIL_MIN, $DETAIL_MAX)"

zero_streak=0
for ((b = 1; b <= MAX_BATCHES; b++)); do
  before=$(count_rows)
  BATCH_LOG="$LOG_DIR/batch_${b}_$(date +%Y%m%d_%H%M%S).log"
  log "--- Batch $b start; CSV=$before rows ---"
  log "    batch_log=$BATCH_LOG"

  set +e
  "$VENV/bin/python" scraper.py \
    --links-in "$SLUGS" \
    --detail-delay-random --detail-delay-min "$DETAIL_MIN" --detail-delay-max "$DETAIL_MAX" \
    --cf-abort-threshold 3 \
    --max-details "$BATCH_SIZE" \
    --out "$CSV" >>"$BATCH_LOG" 2>&1 &
  PYPID=$!
  echo "$PYPID" >"$LOG_DIR/crawl_python.pid"
  wait "$PYPID"
  EC=$?
  set -e

  after=$(count_rows)
  delta=$((after - before))
  log "Batch $b done: exit=$EC, +$delta rows (now $after total)"

  if grep -q "Nothing to crawl" "$BATCH_LOG" 2>/dev/null; then
    log "All slugs done. Exiting."
    break
  fi

  cf_aborted=0
  if grep -q "Aborting:.*consecutive CF blocks" "$BATCH_LOG" 2>/dev/null; then
    cf_aborted=1
    log "CF abort detected this batch."
  fi

  if [ "$delta" -le 0 ]; then
    zero_streak=$((zero_streak + 1))
    log "Zero-progress streak=$zero_streak"
    if [ "$zero_streak" -ge 2 ]; then
      log "Two consecutive 0-row batches — stopping. User intervention needed (CF cooldown longer? proxy?)."
      exit 3
    fi
  else
    zero_streak=0
  fi

  if (( b >= MAX_BATCHES )); then
    log "Hit MAX_BATCHES=$MAX_BATCHES — stopping."
    break
  fi

  if [ "$cf_aborted" -eq 1 ]; then
    SLEEP_S="$COOLDOWN_CF"
    log "Cooldown ${SLEEP_S}s (CF mode)..."
  else
    SLEEP_S="$COOLDOWN_OK"
    log "Cooldown ${SLEEP_S}s (clean batch)..."
  fi
  sleep "$SLEEP_S"
done

final=$(count_rows)
log "=== Batch crawler finished. Final CSV row count: $final ==="
