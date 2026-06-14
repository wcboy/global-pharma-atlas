#!/usr/bin/env bash
# Background TR scraper; health checks at 1 / 3 / 5 / 10 min from start; then wait until done.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"
mkdir -p logs
# BOT001 root = TR_IlacFiyati_Scraper/../../..
DATA_TR="$(cd "$ROOT/../../.." && pwd)/data/RAW_DATA/TR"
mkdir -p "$DATA_TR"
OUT_CSV="${OUT_CSV:-$DATA_TR/001_TR_ilacfiyati_raw_$(date +%Y%m%d).csv}"
LOG="${LOG:-$ROOT/logs/crawl_session_$(date +%Y%m%d_%H%M%S).log}"
HEADLESS="${HEADLESS:-1}"
PIDFILE="$ROOT/logs/crawl_python.pid"
echo "$LOG" >"$ROOT/logs/latest_session_log.txt"
echo "$OUT_CSV" >"$ROOT/logs/latest_session_out.txt"

echo "=== TR crawl session ===" | tee "$LOG"
echo "OUT_CSV=$OUT_CSV" | tee -a "$LOG"
echo "HEADLESS=$HEADLESS" | tee -a "$LOG"
date -u +"%Y-%m-%dT%H:%M:%SZ start" | tee -a "$LOG"

VENV="$ROOT/.venv"
if [[ ! -x "$VENV/bin/python" ]]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install -q -r requirements.txt
for _try in 1 2 3 4 5; do
  if "$VENV/bin/python" -m playwright install chromium >>"$LOG" 2>&1; then
    break
  fi
  echo "playwright install retry $_try" | tee -a "$LOG"
  sleep $((15 * _try))
done

LIST_DELAY_MIN="${LIST_DELAY_MIN:-3.0}"
LIST_DELAY_MAX="${LIST_DELAY_MAX:-8.0}"
(
  HEADLESS="$HEADLESS" "$VENV/bin/python" scraper.py \
    --detail-delay-random \
    --list-delay-random --list-delay-min "$LIST_DELAY_MIN" --list-delay-max "$LIST_DELAY_MAX" \
    --out "$OUT_CSV" >>"$LOG" 2>&1
  echo $? >"${LOG%.log}.exitcode"
) &
CPID=$!
echo "$CPID" >"$PIDFILE"
echo "python_pid=$CPID" | tee -a "$LOG"

health() {
  local phase="$1"
  echo "" | tee -a "$LOG"
  echo "=== health $phase ===" | tee -a "$LOG"
  date -u +"%Y-%m-%dT%H:%M:%SZ" | tee -a "$LOG"
  if ! kill -0 "$CPID" 2>/dev/null; then
    echo "crawler process not running" | tee -a "$LOG"
    wait "$CPID" || true
    local ec=1
    if [[ -f "${LOG%.log}.exitcode" ]]; then
      ec="$(cat "${LOG%.log}.exitcode")"
      echo "exitcode=$ec" | tee -a "$LOG"
    fi
    # 2 = finished (caller may exit whole script with ec)
    if [[ -f "${LOG%.log}.exitcode" ]]; then return 2; fi
    return 1
  fi
  echo "crawler ok (pid $CPID)" | tee -a "$LOG"
  if grep -E "Still blocked \(Cloudflare\)|Cloudflare-style challenge|ERROR|Traceback" "$LOG" >/dev/null 2>&1; then
    echo "--- matching lines (last 20) ---" | tee -a "$LOG"
    grep -E "Still blocked \(Cloudflare\)|Cloudflare-style challenge|ERROR|Traceback" "$LOG" 2>/dev/null | tail -n 20 | tee -a "$LOG"
    echo "(review warnings/errors above)" | tee -a "$LOG"
  else
    echo "no ERROR/Traceback/CF-still-blocked in log yet" | tee -a "$LOG"
  fi
  echo "--- last 8 log lines ---" | tee -a "$LOG"
  tail -n 8 "$LOG" | tee -a "$LOG"
  return 0
}

run_health() {
  local phase="$1"
  health "$phase"
  local st=$?
  if [[ "$st" -eq 2 ]]; then
    echo "Crawl finished before next checkpoint." | tee -a "$LOG"
    exit "$(cat "${LOG%.log}.exitcode")"
  fi
  if [[ "$st" -ne 0 ]]; then exit 1; fi
}

# 1 min
sleep 60
run_health "1min"

# 3 min total (2 more min)
sleep 120
run_health "3min"

# 5 min total (2 more min)
sleep 120
run_health "5min"

# 10 min total (5 more min)
sleep 300
run_health "10min"

echo "" | tee -a "$LOG"
echo "=== first 10min checks done; waiting for crawl to finish ===" | tee -a "$LOG"
wait "$CPID" || true
EC=0
if [[ -f "${LOG%.log}.exitcode" ]]; then
  EC="$(cat "${LOG%.log}.exitcode")"
fi
date -u +"%Y-%m-%dT%H:%M:%SZ finished exit=$EC" | tee -a "$LOG"
exit "$EC"
