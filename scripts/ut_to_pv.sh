#!/usr/bin/env bash
# 2-hop bulk: released + "Under Testing" -> Ready for Deploy -> Pending Verification
# Usage: ut_to_pv.sh <LIMIT>            (executes)
#        DRY_RUN=1 ut_to_pv.sh <LIMIT>  (lists only, no changes)
# Logs EVERY processed ticket to logs/ut_to_pv_log.tsv
set -u
source "$(cd "$(dirname "$0")/.."; pwd)/.env"
LIMIT="${1:-5}"
DRY_RUN="${DRY_RUN:-0}"
LOG="$(cd "$(dirname "$0")/.."; pwd)/logs/ut_to_pv_log.tsv"
NOW=$(date +%s)
CURL=(curl -sS --http1.1 --retry 5 --retry-all-errors --connect-timeout 15 --max-time 60
  -H "Authorization: Bearer ${JIRA_TOKEN}" -H "Accept: application/json" -H "Content-Type: application/json")

jget() { "${CURL[@]}" "${JIRA_URL}$1" 2>/dev/null; }
jpost() { "${CURL[@]}" -o /dev/null -w '%{http_code}' -X POST "${JIRA_URL}$1" --data "$2" 2>/dev/null; }
tid_for() { jget "/rest/api/2/issue/$1/transitions" | jq -r --arg s "$2" '.transitions[]|select(.to.name==$s)|.id' | head -1; }
row() { printf '%-11s | %-9s | %-12s | %s\n' "$1" "$2" "$3" "$4"; }
logit() { printf '%s\t%s\t%s\t%s\n' "$(date -u +%FT%TZ)" "$1" "UnderTesting->PendingVerification" "$2" >> "$LOG"; }

JQL='project = YOBO AND fixVersion in releasedVersions() AND status = "Under Testing" ORDER BY key ASC'
ENC=$(jq -rn --arg q "$JQL" '$q|@uri')
KEYS=$(jget "/rest/api/2/search?maxResults=${LIMIT}&fields=key&jql=${ENC}" | jq -r '.issues[].key' 2>/dev/null)
[ -z "$KEYS" ] && { echo "No matching tickets."; exit 0; }

row "KEY" "DAYS-IN-UT" "RESULT" "SUMMARY"
echo "------------+-----------+--------------+------------------------------"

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

  if [ "$cur" = "Under Testing" ]; then
    t1=$(tid_for "$k" "Ready for Deploy")
    if [ -z "$t1" ]; then row "$k" "${days}d" "FAIL-h1" "no RfD transition"; logit "$k" "FAIL-h1-nochange"; continue; fi
    c1=$(jpost "/rest/api/2/issue/${k}/transitions" "$(jq -nc --arg id "$t1" '{transition:{id:$id}}')")
    if [ "$c1" != "204" ]; then row "$k" "${days}d" "ERR-h1:$c1" "hop1 failed (no change)"; logit "$k" "ERR-h1:$c1"; continue; fi
  fi

  t2=$(tid_for "$k" "Pending Verification")
  if [ -z "$t2" ]; then row "$k" "${days}d" "STUCK-RfD" "at RfD, no PV transition"; logit "$k" "PARTIAL-at-ReadyForDeploy"; continue; fi
  c2=$(jpost "/rest/api/2/issue/${k}/transitions" "$(jq -nc --arg id "$t2" '{transition:{id:$id}}')")
  if [ "$c2" != "204" ]; then row "$k" "${days}d" "ERR-h2:$c2" "at RfD, hop2 failed"; logit "$k" "PARTIAL-at-ReadyForDeploy"; continue; fi

  final=$(jget "/rest/api/2/issue/${k}?fields=status" | jq -r '.fields.status.name')
  if [ "$final" = "Pending Verification" ]; then res="OK"; else res="CHK:$final"; fi
  row "$k" "${days}d" "$res" "$summary"
  logit "$k" "$res"
done
