#!/usr/bin/env bash
# Loop ut_to_pv.sh in batches of 50 until no "Under Testing" released tickets remain.
set -u
source "$(cd "$(dirname "$0")/.."; pwd)/.env"
BATCH=50
MAX_ITER=15   # safety cap: 15*50=750 >> remaining
CURL=(curl -sS --http1.1 --retry 5 --retry-all-errors --connect-timeout 15 --max-time 60
  -H "Authorization: Bearer ${JIRA_TOKEN}" -H "Accept: application/json")

remaining() {
  local jql='project = YOBO AND fixVersion in releasedVersions() AND status = "Under Testing"'
  local enc; enc=$(jq -rn --arg q "$jql" '$q|@uri')
  "${CURL[@]}" "${JIRA_URL}/rest/api/2/search?maxResults=0&fields=key&jql=${enc}" 2>/dev/null | jq -r '.total // "ERR"'
}

echo "### START — remaining Under Testing (released): $(remaining)"
echo
for i in $(seq 1 "$MAX_ITER"); do
  before=$(remaining)
  if [ "$before" = "0" ] || [ "$before" = "ERR" ]; then echo "### No more to process (remaining=$before). Stopping."; break; fi
  echo "===== BATCH $i (remaining before: $before) ====="
  "$(dirname "$0")/ut_to_pv.sh" "$BATCH"
  after=$(remaining)
  echo "----- batch $i done. remaining now: $after -----"
  echo
  if [ "$after" = "$before" ]; then echo "### No progress this batch (stuck). Stopping for safety."; break; fi
done
echo "### FINISHED — remaining Under Testing (released): $(remaining)"
