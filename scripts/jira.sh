#!/usr/bin/env bash
# Jira Server/Data Center helper (Personal Access Token / Bearer auth, REST API v2)
# Config is read from the project .env which must define:
#   JIRA_URL="https://jira.yourcompany.com"   (no trailing slash)
#   JIRA_TOKEN="<your personal access token>"
# The token is never printed by this script.
set -euo pipefail

CONFIG="$(cd "$(dirname "$0")/.."; pwd)/.env"
[ -f "$CONFIG" ] || { echo "ERROR: $CONFIG not found. Create it first (see setup)." >&2; exit 1; }
# shellcheck disable=SC1090
set -a; source "$CONFIG"; set +a
: "${JIRA_URL:?JIRA_URL not set in env}"
: "${JIRA_TOKEN:?JIRA_TOKEN not set in env}"
JIRA_URL="${JIRA_URL%/}"

_api() { # method path [json-body]
  local method="$1" path="$2" body="${3:-}"
  local args=(-sS -w $'\n%{http_code}' -X "$method"
    -H "Authorization: Bearer ${JIRA_TOKEN}"
    -H "Accept: application/json" -H "Content-Type: application/json")
  [ -n "$body" ] && args+=(--data "$body")
  curl "${args[@]}" "${JIRA_URL}${path}"
}

_call() { # method path [body] -> prints body, fails on http>=400
  local out http
  out="$(_api "$@")"
  http="${out##*$'\n'}"; body="${out%$'\n'*}"
  if [ "$http" -ge 400 ]; then
    echo "HTTP $http" >&2
    echo "$body" | jq . 2>/dev/null >&2 || echo "$body" >&2
    return 1
  fi
  printf '%s' "$body"
}

cmd="${1:-help}"; shift || true
case "$cmd" in
  whoami)
    _call GET /rest/api/2/myself | jq '{name, displayName, emailAddress}' ;;

  get) # get KEY [fields]  e.g. get PROJ-12 summary,status,assignee
    key="$1"; fields="${2:-summary,status,assignee,priority,labels}"
    _call GET "/rest/api/2/issue/${key}?fields=${fields}" | jq '.' ;;

  status) # status KEY
    key="$1"
    _call GET "/rest/api/2/issue/${key}?fields=status,summary" \
      | jq -r '"\(.key)  [\(.fields.status.name)]  \(.fields.summary)"' ;;

  transitions) # transitions KEY  -> list what you can move it to
    key="$1"
    _call GET "/rest/api/2/issue/${key}/transitions" \
      | jq -r '.transitions[] | "\(.id)\t\(.name) -> \(.to.name)"' ;;

  move) # move KEY "Transition Name"   (matches transition name, case-insensitive)
    key="$1"; want="$2"
    tid="$(_call GET "/rest/api/2/issue/${key}/transitions" \
      | jq -r --arg w "$want" '.transitions[] | select((.name|ascii_downcase)==($w|ascii_downcase)) | .id' | head -1)"
    if [ -z "$tid" ]; then
      echo "No transition named \"$want\" available on $key. Options:" >&2
      _call GET "/rest/api/2/issue/${key}/transitions" | jq -r '.transitions[] | "  - \(.name) -> \(.to.name)"' >&2
      exit 1
    fi
    _call POST "/rest/api/2/issue/${key}/transitions" "$(jq -nc --arg id "$tid" '{transition:{id:$id}}')" >/dev/null
    echo "Moved $key via \"$want\"."; "$0" status "$key" ;;

  set) # set KEY field JSON-VALUE   e.g. set PROJ-12 summary '"New title"'
       #                                  set PROJ-12 labels '["a","b"]'
    key="$1"; field="$2"; value="$3"
    body="$(jq -nc --arg f "$field" --argjson v "$value" '{fields: {($f): $v}}')"
    _call PUT "/rest/api/2/issue/${key}" "$body" >/dev/null
    echo "Updated $key.$field"; "$0" get "$key" "$field" ;;

  assign) # assign KEY username   (Server/DC uses username; "" or -1 to unassign)
    key="$1"; user="${2:-}"
    _call PUT "/rest/api/2/issue/${key}/assignee" "$(jq -nc --arg n "$user" '{name:$n}')" >/dev/null
    echo "Assigned $key -> ${user:-unassigned}" ;;

  comment) # comment KEY "text"
    key="$1"; text="$2"
    _call POST "/rest/api/2/issue/${key}/comment" "$(jq -nc --arg b "$text" '{body:$b}')" \
      | jq -r '"Comment added by \(.author.displayName)."' ;;

  search) # search "JQL"   e.g. search 'assignee = currentUser() AND status != Done'
    jql="$1"
    _call GET "/rest/api/2/search?maxResults=25&fields=summary,status&jql=$(jq -rn --arg q "$jql" '$q|@uri')" \
      | jq -r '.issues[] | "\(.key)  [\(.fields.status.name)]  \(.fields.summary)"' ;;

  help|*)
    cat >&2 <<'EOF'
Jira helper commands:
  jira.sh whoami                       test auth
  jira.sh status KEY                   show a ticket's status
  jira.sh get KEY [fields]             show fields (default: summary,status,assignee,priority,labels)
  jira.sh transitions KEY              list available status transitions
  jira.sh move KEY "In Progress"       transition status by name
  jira.sh set KEY field JSON-VALUE     update a field   (value is JSON: '"text"', '["a"]', 5)
  jira.sh assign KEY username          (re)assign; empty username unassigns
  jira.sh comment KEY "text"           add a comment
  jira.sh search "JQL"                 run a JQL search
EOF
    ;;
esac
