#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# disk_reporter.sh
#
# Thin wrapper around disk_reporter.py.
# Use this script in crontab so you don't need to remember Python paths.
#
# Usage:
#   ./disk_reporter.sh                          # scan /, warn at 80%
#   ./disk_reporter.sh /home 85                 # scan /home, warn at 85%
#   SLACK_WEBHOOK_URL=https://... ./disk_reporter.sh   # with Slack
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCAN_PATH="${1:-/}"
THRESHOLD="${2:-80}"
TOP_N="${3:-10}"
LOG_DIR="${SCRIPT_DIR}/reports"
TIMESTAMP="$(date +%Y-%m-%d_%H-%M-%S)"
LOG_FILE="${LOG_DIR}/report_${TIMESTAMP}.txt"

mkdir -p "${LOG_DIR}"

echo "Running disk usage report at $(date)"
echo "Scan path : ${SCAN_PATH}"
echo "Threshold : ${THRESHOLD}%"
echo "Output    : ${LOG_FILE}"
echo ""

python3 "${SCRIPT_DIR}/disk_reporter.py" \
  --path       "${SCAN_PATH}" \
  --threshold  "${THRESHOLD}" \
  --top        "${TOP_N}" \
  --output     "${LOG_FILE}" \
  ${SLACK_WEBHOOK_URL:+--slack-webhook "${SLACK_WEBHOOK_URL}"}

EXIT_CODE=$?

if [ ${EXIT_CODE} -eq 1 ]; then
  echo ""
  echo "EXIT CODE 1: One or more partitions are above ${THRESHOLD}% threshold."
  echo "Check the report at: ${LOG_FILE}"
fi

exit ${EXIT_CODE}
