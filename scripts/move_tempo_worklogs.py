#!/usr/bin/env python3
"""Move the authenticated user's Jira/Tempo worklogs by a fixed day offset.

Defaults to dry-run. Uses Jira's worklog API so the existing worklog is updated
in place instead of being deleted/recreated.
"""
import argparse
import datetime as dt
import json
import os
import sys
import time
import urllib.parse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.config import JIRA_URL, TOKEN, LOGS_DIR  # noqa: E402


CONFIRM = "MOVE_TEMPO_DATES"


def parse_day(value):
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected YYYY-MM-DD, got {value!r}")


def parse_started(value):
    return dt.datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%f%z")


def session():
    s = requests.Session()
    s.trust_env = False
    s.headers.update(
        {
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
    )
    return s


def request_json(s, method, path, **kwargs):
    url = f"{JIRA_URL}{path}"
    r = s.request(method, url, timeout=60, **kwargs)
    if r.status_code >= 400:
        raise RuntimeError(f"{method} {path} failed: HTTP {r.status_code}: {r.text[:500]}")
    if not r.text:
        return None
    return r.json()


def jira_search(s, jql):
    issues = []
    start_at = 0
    while True:
        params = {
            "jql": jql,
            "fields": "key,summary",
            "startAt": start_at,
            "maxResults": 100,
        }
        path = "/rest/api/2/search?" + urllib.parse.urlencode(params)
        data = request_json(s, "GET", path)
        issues.extend(data.get("issues", []))
        start_at += data.get("maxResults", 0)
        if start_at >= data.get("total", 0):
            return issues


def issue_worklogs(s, issue_key):
    out = []
    start_at = 0
    while True:
        path = f"/rest/api/2/issue/{issue_key}/worklog?startAt={start_at}&maxResults=1000"
        data = request_json(s, "GET", path)
        out.extend(data.get("worklogs", []))
        start_at += data.get("maxResults", 0)
        if start_at >= data.get("total", 0):
            return out


def same_user(author, myself):
    candidates = {
        author.get("name"),
        author.get("key"),
        author.get("accountId"),
        author.get("emailAddress"),
    }
    expected = {
        myself.get("name"),
        myself.get("key"),
        myself.get("accountId"),
        myself.get("emailAddress"),
    }
    return bool((candidates - {None, ""}) & (expected - {None, ""}))


def collect_moves(s, start, end, offset_days):
    myself = request_json(s, "GET", "/rest/api/2/myself")
    author_jql = "currentUser()"
    jql = (
        f"worklogAuthor = {author_jql} "
        f'AND worklogDate >= "{start.isoformat()}" '
        f'AND worklogDate <= "{end.isoformat()}" '
        "ORDER BY key"
    )
    issues = jira_search(s, jql)
    moves = []
    for issue in issues:
        key = issue["key"]
        summary = (issue.get("fields") or {}).get("summary") or ""
        for wl in issue_worklogs(s, key):
            started = wl.get("started")
            if not started or not same_user(wl.get("author") or {}, myself):
                continue
            old_dt = parse_started(started)
            old_day = old_dt.date()
            if start <= old_day <= end:
                new_dt = old_dt + dt.timedelta(days=offset_days)
                moves.append(
                    {
                        "issue": key,
                        "summary": summary,
                        "id": wl["id"],
                        "old_started": started,
                        "new_started": new_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3]
                        + new_dt.strftime("%z"),
                        "old_date": old_day.isoformat(),
                        "new_date": new_dt.date().isoformat(),
                        "seconds": wl.get("timeSpentSeconds"),
                        "comment": wl.get("comment") or "",
                        "visibility": wl.get("visibility"),
                        "raw": wl,
                    }
                )
    return myself, issues, sorted(moves, key=lambda m: (m["old_started"], m["issue"], m["id"]))


def write_backup(moves, args, myself):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(LOGS_DIR, f"tempo-worklog-move-{stamp}.json")
    payload = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "jira_url": JIRA_URL,
        "user": {
            "name": myself.get("name"),
            "key": myself.get("key"),
            "emailAddress": myself.get("emailAddress"),
        },
        "args": {
            "from": args.date_from.isoformat(),
            "to": args.date_to.isoformat(),
            "offset_days": args.offset_days,
            "apply": args.apply,
        },
        "moves": moves,
    }
    with open(path, "w") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    return path


def update_worklog(s, move):
    raw = move["raw"]
    payload = {
        "comment": move["comment"],
        "started": move["new_started"],
        "timeSpentSeconds": move["seconds"],
    }
    if move.get("visibility"):
        payload["visibility"] = move["visibility"]
    path = f"/rest/api/2/issue/{move['issue']}/worklog/{move['id']}?adjustEstimate=leave"
    request_json(s, "PUT", path, json=payload)
    return raw


def print_summary(myself, issues, moves, backup_path):
    print(f"User: {myself.get('displayName') or myself.get('name')} ({myself.get('name')})")
    print(f"Issues matched by JQL: {len(issues)}")
    print(f"Worklogs selected: {len(moves)}")
    total_hours = sum((m.get("seconds") or 0) for m in moves) / 3600
    print(f"Hours selected: {total_hours:.2f}")
    print(f"Backup: {backup_path}")
    print()
    by_day = {}
    for m in moves:
        by_day.setdefault((m["old_date"], m["new_date"]), [0, 0])
        by_day[(m["old_date"], m["new_date"])][0] += 1
        by_day[(m["old_date"], m["new_date"])][1] += m.get("seconds") or 0
    print("Date moves:")
    for (old_day, new_day), (count, seconds) in sorted(by_day.items()):
        print(f"  {old_day} -> {new_day}: {count} worklog(s), {seconds / 3600:.2f}h")
    print()
    print("Worklogs:")
    for m in moves:
        hours = (m.get("seconds") or 0) / 3600
        print(f"  {m['issue']} #{m['id']}: {m['old_started']} -> {m['new_started']} ({hours:.2f}h)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="date_from", required=True, type=parse_day)
    parser.add_argument("--to", dest="date_to", required=True, type=parse_day)
    parser.add_argument("--offset-days", type=int, default=-7)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()

    if args.date_to < args.date_from:
        raise SystemExit("--to must be on or after --from")
    if args.apply and args.confirm != CONFIRM:
        raise SystemExit(f"Refusing to apply. Re-run with --confirm {CONFIRM!r}.")

    s = session()
    myself, issues, moves = collect_moves(s, args.date_from, args.date_to, args.offset_days)
    backup_path = write_backup(moves, args, myself)
    print_summary(myself, issues, moves, backup_path)

    if not args.apply:
        print()
        print("Dry run only. No Jira worklogs were changed.")
        return

    print()
    print("Applying updates...")
    for idx, move in enumerate(moves, 1):
        update_worklog(s, move)
        print(f"  {idx}/{len(moves)} updated {move['issue']} #{move['id']}")
    print("Done.")


if __name__ == "__main__":
    main()
