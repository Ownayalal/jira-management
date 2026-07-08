#!/usr/bin/env bash
# 1-hop bulk: released + "Ready for Deploy" -> Pending Verification  (transition: "Deployed to Prod")
# Usage: rfd_to_pv.sh <LIMIT>            (executes)
#        DRY_RUN=1 rfd_to_pv.sh <LIMIT>  (lists only, no changes)
# Logs every processed ticket to logs/rfd_to_pv_log.tsv
set -u
source "$(cd "$(dirname "$0")/.."; pwd)/.env"
LIMIT="${1:-5}"
DRY_RUN="${DRY_RUN:-0}"
LOG="$(cd "$(dirname "$0")/.."; pwd)/logs/rfd_to_pv_log.tsv"
NOW=$(date +%s)
CURL=(curl -sS --http1.1 --retry 5 --retry-all-errors --connect-timeout 15 --max-time 60
  -H "Authorization: Bearer ${JIRA_TOKEN}" -H "Accept: application/json" -H "Content-Type: application/json")

jget() { "${CURL[@]}" "${JIRA_URL}$1" 2>/dev/null; }
jpost() { "${CURL[@]}" -o /dev/null -w '%{http_code}' -X POST "${JIRA_URL}$1" --data "$2" 2>/dev/null; }
tid_for() { jget "/rest/api/2/issue/$1/transitions" | jq -r --arg s "$2" '.transitions[]|select(.to.name==$s)|.id' | head -1; }
row() { printf '%-11s | %-11s | %-12s | %s\n' "$1" "$2" "$3" "$4"; }
logit() { printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "ReadyForDeploy->PendingVerification" "$2" >> "$LOG"; }

JQL='project = YOBO AND fixVersion in releasedVersions() AND status = "Ready for Deploy" ORDER BY key ASC'
ENC=$(jq -rn --arg q "$JQL" '$q|@uri')
KEYS=$(jget "/rest/api/2/search?maxResults=${LIMIT}&fields=key&jql=${ENC}" | jq -r '.issues[].key' 2>/dev/null)
[ -z "$KEYS" ] && { echo "No matching tickets."; exit 0; }

row "KEY" "DAYS-IN-RfD" "RESULT" "SUMMARY"
echo "------------+-------------+--------------+------------------------------"

for k in $KEYS; do
  ISSUE=$(jget "/rest/api/2/issue/${k}?expand=changelog&fields=summary,status,created")
  if [ -z "$ISSUE" ]; then row "$k" "?" "ERR-read" "could not fetch"; logit "$k" "ERR-read"; continue; fi
  summary=$(echo "$ISSUE" | jq -r '.fields.summary' | cut -c1-45)
  cur=$(echo "$ISSUE" | jq -r '.fields.status.name')
  entered=$(echo "$ISSUE" | jq -r '
    (.fields.status.name) as $c
    | ([ .changelog.histories[]? | select(any(.items[]?;.field=="status" and .toString==$c)) | .created ] | sort | last)
    // .fields.created | .[0:19] | (strptime("%Y-%m-%dT%H:%M:%S")|mktime)')
  days=$(( (NOW - entered) / 86400 ))

  if [ "$DRY_RUN" = "1" ]; then row "$k" "${days}d" "DRY" "$summary"; continue; fi

  if [ "$cur" != "Ready for Deploy" ]; then row "$k" "${days}d" "SKIP:$cur" "not at RfD anymore"; logit "$k" "SKIP:$cur"; continue; fi
  t=$(tid_for "$k" "Pending Verification")
  if [ -z "$t" ]; then row "$k" "${days}d" "FAIL-noPV" "no PV transition"; logit "$k" "FAIL-noPV"; continue; fi
  c=$(jpost "/rest/api/2/issue/${k}/transitions" "$(jq -nc --arg id "$t" '{transition:{id:$id}}')")
  if [ "$c" != "204" ]; then row "$k" "${days}d" "ERR:$c" "transition failed"; logit "$k" "ERR:$c"; continue; fi

  final=$(jget "/rest/api/2/issue/${k}?fields=status" | jq -r '.fields.status.name')
  [ "$final" = "Pending Verification" ] && res="OK" || res="CHK:$final"
  row "$k" "${days}d" "$res" "$summary"
  logit "$k" "$res"
done
